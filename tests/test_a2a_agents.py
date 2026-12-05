import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from a2a.client import A2ACardResolver, ClientConfig, ClientFactory
from a2a.types import Message, Part, Role, SendMessageRequest

from agent_mesh import client as a2a_client
from agent_mesh import server
from agent_mesh.identity import AgentExecutionDeps, RequestProvenance


class A2AAgentsTest(unittest.IsolatedAsyncioTestCase):
    async def _send_message(
        self,
        httpx_client: httpx.AsyncClient,
        card_path: str,
        text: str,
    ) -> tuple[str, str, str]:
        resolver = A2ACardResolver(
            httpx_client,
            base_url=a2a_client.SERVER_URL,
            agent_card_path=card_path,
        )
        card = await resolver.get_agent_card()
        client = ClientFactory(
            ClientConfig(streaming=False, httpx_client=httpx_client)
        ).create(card)
        request = SendMessageRequest(
            message=Message(
                message_id="test-message",
                role=Role.ROLE_USER,
                parts=[Part(text=text)],
                metadata=RequestProvenance.human_invocation().to_metadata(),
            )
        )

        async with client:
            responses = [response async for response in client.send_message(request)]

        self.assertEqual(len(responses), 1)
        return (
            card.name,
            card.supported_interfaces[0].url,
            a2a_client._response_text(responses[0]),
        )

    async def test_each_card_routes_to_its_own_agent_executor(self) -> None:
        responses = {
            "director": "A haunting, hopeful tone.",
            "story-architect": (
                "1. The lighthouse keeper.\n2. A stormbound island.\n"
                "3. A signal from below."
            ),
            "narrator": "The lantern woke beneath the storm.",
        }
        run_mocks = {
            slug: AsyncMock(return_value=SimpleNamespace(output=response))
            for slug, response in responses.items()
        }

        with (
            patch.object(
                server.agents_by_slug["director"],
                "run",
                run_mocks["director"],
            ),
            patch.object(
                server.agents_by_slug["story-architect"],
                "run",
                run_mocks["story-architect"],
            ),
            patch.object(
                server.agents_by_slug["narrator"],
                "run",
                run_mocks["narrator"],
            ),
        ):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=server.app),
                base_url=a2a_client.SERVER_URL,
            ) as httpx_client:
                (
                    director_result,
                    architect_result,
                    narrator_result,
                ) = await asyncio.gather(
                    self._send_message(
                        httpx_client,
                        "/director/.well-known/agent-card.json",
                        "Set a direction.",
                    ),
                    self._send_message(
                        httpx_client,
                        "/story-architect/.well-known/agent-card.json",
                        "Develop concepts.",
                    ),
                    self._send_message(
                        httpx_client,
                        "/narrator/.well-known/agent-card.json",
                        "Write a scene.",
                    ),
                )

        self.assertEqual(director_result[0], "Director")
        self.assertEqual(
            director_result[1],
            "http://127.0.0.1:8001/director/a2a",
        )
        self.assertEqual(director_result[2], "A haunting, hopeful tone.")
        self.assertEqual(architect_result[0], "Story Architect")
        self.assertEqual(
            architect_result[1],
            "http://127.0.0.1:8001/story-architect/a2a",
        )
        self.assertEqual(
            architect_result[2],
            "1. The lighthouse keeper.\n2. A stormbound island.\n"
            "3. A signal from below.",
        )
        self.assertEqual(narrator_result[0], "Narrator")
        self.assertEqual(
            narrator_result[1],
            "http://127.0.0.1:8001/narrator/a2a",
        )
        self.assertEqual(
            narrator_result[2],
            "The lantern woke beneath the storm.",
        )
        direct_request_deps = AgentExecutionDeps(RequestProvenance.human_invocation())
        run_mocks["director"].assert_awaited_once_with(
            "Set a direction.",
            deps=direct_request_deps,
        )
        run_mocks["story-architect"].assert_awaited_once_with(
            "Develop concepts.",
            deps=direct_request_deps,
        )
        run_mocks["narrator"].assert_awaited_once_with(
            "Write a scene.",
            deps=direct_request_deps,
        )


if __name__ == "__main__":
    unittest.main()
