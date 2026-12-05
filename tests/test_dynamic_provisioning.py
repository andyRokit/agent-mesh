import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from google.protobuf.json_format import MessageToDict
import httpx
from a2a.types import AgentSkill, Message, Part, Role, StreamResponse

from agent_mesh import server
from agent_mesh.agent_config import AgentConfig
from agent_mesh.identity import (
    AgentExecutionDeps,
    ActorIdentity,
    RequestProvenance,
)
from agent_mesh.server import PeerAgent


def _hosted_agents(*names: str) -> list[server.HostedAgent]:
    configs = [
        AgentConfig(
            slug=name.lower().replace(" ", "-"),
            name=name,
            description=f"{name} description.",
            instructions=f"Instructions for {name}.",
            skills=(
                AgentSkill(
                    id="test-skill",
                    name="Test Skill",
                    description="A test skill.",
                    tags=["test"],
                ),
            ),
        )
        for name in names
    ]
    return server.build_hosted_agents(configs, server.model)


class _FakeA2AClient:
    def __init__(self, response_text: str = "Peer response.") -> None:
        self.response_text = response_text
        self.requests: list[object] = []
        self.closed = False

    async def send_message(self, request: object):
        self.requests.append(request)
        yield StreamResponse(
            message=Message(
                message_id="peer-response",
                role=Role.ROLE_AGENT,
                parts=[Part(text=self.response_text)],
            )
        )

    async def close(self) -> None:
        self.closed = True


class _EmptyResponseA2AClient(_FakeA2AClient):
    async def send_message(self, request: object):
        self.requests.append(request)
        if False:
            yield StreamResponse()


class DynamicProvisioningTest(unittest.IsolatedAsyncioTestCase):
    async def test_startup_discovers_catalogue_cards_and_registers_other_agents(self):
        hosted_agents = _hosted_agents("Director", "Narrator", "Story Architect")
        app = server.create_app(hosted_agents)
        original_fetch_catalog = server.fetch_api_catalog

        with patch.object(
            server,
            "fetch_api_catalog",
            new=AsyncMock(wraps=original_fetch_catalog),
        ) as fetch_catalog:
            async with app.router.lifespan_context(app):
                fetch_catalog.assert_awaited_once()
                discovery_client, base_url = fetch_catalog.await_args.args
                self.assertIsInstance(discovery_client, httpx.AsyncClient)
                self.assertEqual(base_url, server.PUBLIC_BASE_URL)
                self.assertEqual(
                    [peer.agent_card.name for peer in app.state.peer_agents],
                    ["Director", "Narrator", "Story Architect"],
                )

                all_capabilities = [
                    peer.agent_card.capabilities for peer in app.state.peer_agents
                ]
                self.assertTrue(
                    all(
                        capabilities == all_capabilities[0]
                        for capabilities in all_capabilities[1:]
                    )
                )

                for hosted in hosted_agents:
                    tool_names = set(hosted.agent._function_toolset.tools)
                    expected = {
                        server._tool_name(other.agent_card.name)
                        for other in hosted_agents
                        if other.agent_card.name != hosted.agent_card.name
                    }
                    self.assertEqual(tool_names, expected)

                director_tools = hosted_agents[0].agent._function_toolset.tools
                self.assertIn("ask_narrator", director_tools)
                self.assertIn("ask_story_architect", director_tools)

        self.assertEqual(app.state.peer_agents, [])
        self.assertIsNone(app.state.a2a_httpx_client)

    async def test_peer_tool_uses_card_metadata_and_returns_a2a_response(self):
        caller, peer_hosted = _hosted_agents("Caller", "Story Architect")
        fake_client = _FakeA2AClient("An idea from the peer.")
        server.register_peer_tools(
            [caller],
            [PeerAgent(agent_card=peer_hosted.agent_card, client=fake_client)],
        )

        tool = caller.agent._function_toolset.tools["ask_story_architect"]
        self.assertEqual(
            tool.description,
            "Send a prompt to Story Architect. Story Architect description.",
        )
        self.assertEqual(tool.function_schema.json_schema["required"], ["prompt"])

        context = SimpleNamespace(
            deps=AgentExecutionDeps(RequestProvenance.human_invocation())
        )
        result = await tool.function(context, prompt="Develop three concepts.")

        self.assertEqual(result, "An idea from the peer.")
        self.assertEqual(len(fake_client.requests), 1)
        sent_message = fake_client.requests[0].message
        self.assertEqual(sent_message.role, Role.ROLE_USER)
        self.assertEqual(sent_message.parts[0].text, "Develop three concepts.")
        self.assertEqual(
            MessageToDict(sent_message.metadata),
            RequestProvenance(
                originator=ActorIdentity.human(),
                caller=ActorIdentity.agent(caller.agent_card),
            ).to_metadata(),
        )
        self.assertTrue(sent_message.message_id)

        await tool.function(context, prompt="Try another prompt.")
        self.assertNotEqual(
            fake_client.requests[0].message.message_id,
            fake_client.requests[1].message.message_id,
        )

    async def test_nested_peer_call_preserves_originator_and_uses_card_identity(self):
        director, story_architect, narrator = _hosted_agents(
            "Director",
            "Story Architect",
            "Narrator",
        )
        fake_client = _FakeA2AClient()
        server.register_peer_tools(
            [story_architect],
            [PeerAgent(agent_card=narrator.agent_card, client=fake_client)],
        )
        tool = story_architect.agent._function_toolset.tools["ask_narrator"]
        incoming_provenance = RequestProvenance(
            originator=ActorIdentity.human(),
            caller=ActorIdentity.agent(director.agent_card),
        )

        await tool.function(
            SimpleNamespace(deps=AgentExecutionDeps(incoming_provenance)),
            prompt="Write a scene.",
        )

        self.assertEqual(
            MessageToDict(fake_client.requests[0].message.metadata),
            RequestProvenance(
                originator=ActorIdentity.human(),
                caller=ActorIdentity.agent(story_architect.agent_card),
            ).to_metadata(),
        )

    async def test_director_and_story_architect_call_expected_peers(self):
        director, story_architect, narrator = _hosted_agents(
            "Director",
            "Story Architect",
            "Narrator",
        )
        cases = (
            (director, story_architect, "ask_story_architect"),
            (director, narrator, "ask_narrator"),
            (story_architect, narrator, "ask_narrator"),
        )

        for caller, recipient, tool_name in cases:
            with self.subTest(
                caller=caller.agent_card.name,
                recipient=recipient.agent_card.name,
            ):
                fake_client = _FakeA2AClient()
                server.register_peer_tools(
                    [caller],
                    [PeerAgent(agent_card=recipient.agent_card, client=fake_client)],
                )
                context = SimpleNamespace(
                    deps=AgentExecutionDeps(RequestProvenance.human_invocation())
                )
                await caller.agent._function_toolset.tools[tool_name].function(
                    context,
                    prompt="Continue.",
                )

                metadata = MessageToDict(fake_client.requests[0].message.metadata)
                self.assertEqual(
                    metadata["agent_mesh"]["caller"],
                    {"type": "agent", "name": caller.agent_card.name},
                )
                self.assertEqual(
                    metadata["agent_mesh"]["originator"],
                    {"type": "human"},
                )

    async def test_peer_tool_reports_a_missing_response(self):
        caller, peer_hosted = _hosted_agents("Caller", "Peer")
        server.register_peer_tools(
            [caller],
            [
                PeerAgent(
                    agent_card=peer_hosted.agent_card,
                    client=_EmptyResponseA2AClient(),
                )
            ],
        )
        tool = caller.agent._function_toolset.tools["ask_peer"]
        context = SimpleNamespace(
            deps=AgentExecutionDeps(RequestProvenance.human_invocation())
        )

        with self.assertRaisesRegex(RuntimeError, "returned no response"):
            await tool.function(context, prompt="Hello.")

    async def test_peer_tool_name_collisions_fail_clearly(self):
        caller, first, second = _hosted_agents(
            "Caller",
            "Data Agent",
            "Data-Agent",
        )

        with self.assertRaisesRegex(
            ValueError,
            "tool name collision.*Data Agent.*Data-Agent",
        ):
            server.register_peer_tools(
                [caller],
                [
                    PeerAgent(
                        agent_card=first.agent_card,
                        client=_FakeA2AClient(),
                    ),
                    PeerAgent(
                        agent_card=second.agent_card,
                        client=_FakeA2AClient(),
                    ),
                ],
            )

    async def test_shutdown_closes_peer_clients_before_shared_httpx_client(self):
        hosted_agents = _hosted_agents("Director", "Narrator")
        app = server.create_app(hosted_agents)
        events: list[str] = []
        real_async_client = httpx.AsyncClient
        real_asgi_transport = httpx.ASGITransport

        class TrackingAsyncClient(real_async_client):
            def __init__(self, *args, **kwargs):
                self.client_kind = (
                    "discovery"
                    if isinstance(kwargs.get("transport"), real_asgi_transport)
                    else "rpc"
                )
                super().__init__(*args, **kwargs)

            async def aclose(self) -> None:
                events.append(f"{self.client_kind}-httpx-closed")
                await super().aclose()

            async def __aexit__(self, exc_type, exc_value, traceback) -> None:
                if self.client_kind == "discovery":
                    events.append("discovery-httpx-closed")
                await super().__aexit__(exc_type, exc_value, traceback)

        created_clients: list[_FakeA2AClient] = []

        def create_peer_client(_card):
            events.append("peer-client-created")
            client = _FakeA2AClient()
            original_close = client.close

            async def close_peer_client() -> None:
                events.append("peer-client-closed")
                await original_close()

            client.close = close_peer_client
            created_clients.append(client)
            return client

        with (
            patch.object(server.httpx, "AsyncClient", TrackingAsyncClient),
            patch.object(server, "ClientFactory") as factory_class,
        ):
            factory_class.return_value.create.side_effect = create_peer_client
            async with app.router.lifespan_context(app):
                self.assertEqual(
                    [peer.agent_card.name for peer in app.state.peer_agents],
                    ["Director", "Narrator"],
                )

        self.assertEqual(len(created_clients), 2)
        self.assertTrue(all(client.closed for client in created_clients))
        discovery_closed = events.index("discovery-httpx-closed")
        first_peer_created = events.index("peer-client-created")
        self.assertLess(discovery_closed, first_peer_created)
        rpc_closed = events.index("rpc-httpx-closed")
        peer_closed_indexes = [
            index
            for index, event in enumerate(events)
            if event == "peer-client-closed"
        ]
        self.assertTrue(all(index < rpc_closed for index in peer_closed_indexes))
        self.assertEqual(events.count("rpc-httpx-closed"), 1)


if __name__ == "__main__":
    unittest.main()
