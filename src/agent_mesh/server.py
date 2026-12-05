from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
import re
from typing import Awaitable, Callable, Sequence
from urllib.parse import urljoin, urlsplit
from uuid import uuid4

import httpx
import uvicorn
from a2a.client import A2ACardResolver, Client, ClientConfig, ClientFactory
from google.protobuf.json_format import MessageToDict
from pydantic_ai import Agent, RunContext
from pydantic_ai.models.ollama import OllamaModel
from pydantic_ai.providers.ollama import OllamaProvider
from starlette.applications import Starlette
from starlette.types import Lifespan

from a2a.server.agent_execution import AgentExecutor
from a2a.server.agent_execution.context import RequestContext
from a2a.server.events.event_queue import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.tasks import TaskUpdater
from a2a.server.tasks.inmemory_task_store import InMemoryTaskStore
from a2a.types import (
    AgentCapabilities,
    AgentCard,
    AgentInterface,
    Message,
    Part,
    Role,
    SendMessageRequest,
)
from a2a.utils.constants import PROTOCOL_VERSION_CURRENT

from agent_mesh.agent_config import AgentConfig, load_agent_configs
from agent_mesh.catalog import CatalogService, fetch_api_catalog
from agent_mesh.client import _response_text
from agent_mesh.hosting import A2AHosting, AgentRegistration
from agent_mesh.identity import AgentExecutionDeps, RequestProvenance

AGENTS_DIRECTORY = Path(__file__).with_name("agents")
PUBLIC_BASE_URL = "http://127.0.0.1:8001"

model = OllamaModel(
    "qwen3.5-9b-8k:latest",
    provider=OllamaProvider(base_url="http://localhost:11434/v1"),
)


class OllamaAgentExecutor(AgentExecutor):
    def __init__(self, agent: Agent[AgentExecutionDeps, str]) -> None:
        self.agent = agent

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        task_id = context.task_id
        context_id = context.context_id
        if task_id is None or context_id is None:
            raise RuntimeError("The A2A request context is missing task or context IDs.")

        message = context.message
        metadata = MessageToDict(message.metadata) if message is not None else {}
        provenance = RequestProvenance.from_metadata(metadata)
        result = await self.agent.run(
            context.get_user_input(),
            deps=AgentExecutionDeps(provenance=provenance),
        )
        updater = TaskUpdater(event_queue, task_id, context_id)
        reply = updater.new_agent_message([Part(text=result.output)])
        await event_queue.enqueue_event(reply)

    async def cancel(
        self, context: RequestContext, event_queue: EventQueue
    ) -> None:
        del context, event_queue


@dataclass(frozen=True)
class HostedAgent:
    config: AgentConfig
    agent: Agent[AgentExecutionDeps, str]
    agent_card: AgentCard
    request_handler: DefaultRequestHandler
    registration: AgentRegistration


@dataclass(frozen=True)
class PeerAgent:
    agent_card: AgentCard
    client: Client


def build_hosted_agents(
    configs: Sequence[AgentConfig],
    shared_model: OllamaModel,
) -> list[HostedAgent]:
    hosted_agents: list[HostedAgent] = []
    for config in configs:
        rpc_url = f"/{config.slug}/a2a"
        card_url = f"/{config.slug}/.well-known/agent-card.json"
        agent: Agent[AgentExecutionDeps, str] = Agent(
            shared_model,
            name=config.name,
            description=config.description,
            instructions=config.instructions,
        )
        agent_card = AgentCard(
            name=config.name,
            description=config.description,
            version="1.0.0",
            supported_interfaces=[
                AgentInterface(
                    url=f"{PUBLIC_BASE_URL}{rpc_url}",
                    protocol_binding="JSONRPC",
                    protocol_version=PROTOCOL_VERSION_CURRENT,
                )
            ],
            capabilities=AgentCapabilities(),
            default_input_modes=["text/plain"],
            default_output_modes=["text/plain"],
            skills=list(config.skills),
        )
        request_handler = DefaultRequestHandler(
            agent_executor=OllamaAgentExecutor(agent),
            task_store=InMemoryTaskStore(),
            agent_card=agent_card,
        )
        registration = AgentRegistration(
            agent_card=agent_card,
            request_handler=request_handler,
            agent_card_url=card_url,
            rpc_url=rpc_url,
        )
        hosted_agents.append(
            HostedAgent(
                config=config,
                agent=agent,
                agent_card=agent_card,
                request_handler=request_handler,
                registration=registration,
            )
        )
    return hosted_agents


def _tool_name(agent_name: str) -> str:
    normalized_name = re.sub(r"[^a-z0-9_]+", "_", agent_name.casefold()).strip("_")
    return f"ask_{normalized_name or 'agent'}"[:64]


def _make_peer_tool(
    client: Client,
    caller_card: AgentCard,
) -> Callable[[RunContext[AgentExecutionDeps], str], Awaitable[str]]:
    async def ask_peer(
        ctx: RunContext[AgentExecutionDeps],
        prompt: str,
    ) -> str:
        request = SendMessageRequest(
            message=Message(
                message_id=str(uuid4()),
                role=Role.ROLE_USER,
                parts=[Part(text=prompt)],
                metadata=ctx.deps.provenance.with_agent_caller(
                    caller_card
                ).to_metadata(),
            )
        )
        response_text: str | None = None
        async for response in client.send_message(request):
            response_text = _response_text(response)

        if response_text is None:
            raise RuntimeError("The A2A peer returned no response.")
        return response_text

    return ask_peer


def register_peer_tools(
    hosted_agents: Sequence[HostedAgent],
    peers: Sequence[PeerAgent],
) -> None:
    for hosted in hosted_agents:
        own_endpoints = {
            interface.url for interface in hosted.agent_card.supported_interfaces
        }
        peer_tools: dict[str, AgentCard] = {}
        for peer in peers:
            card = peer.agent_card
            peer_endpoints = {
                interface.url for interface in card.supported_interfaces
            }
            if (
                card.name == hosted.agent_card.name
                or own_endpoints.intersection(peer_endpoints)
            ):
                continue

            name = _tool_name(card.name)
            previous_card = peer_tools.get(name)
            if previous_card is not None:
                raise ValueError(
                    f"Agent tool name collision for {name!r}: "
                    f"{previous_card.name!r} and {card.name!r}"
                )
            peer_tools[name] = card
            hosted.agent.tool(
                _make_peer_tool(peer.client, hosted.agent_card),
                name=name,
                description=f"Send a prompt to {card.name}. {card.description}",
            )


async def _resolve_catalog_cards(
    httpx_client: httpx.AsyncClient,
    services: Sequence[CatalogService],
) -> list[AgentCard]:
    cards: list[AgentCard] = []
    for service in services:
        for link in service.describedby:
            card_url = urljoin(f"{PUBLIC_BASE_URL}/", link.href)
            parsed_url = urlsplit(card_url)
            if not parsed_url.scheme or not parsed_url.netloc or not parsed_url.path:
                raise ValueError(
                    f"API Catalogue Agent Card URL is not absolute: {link.href!r}"
                )
            base_url = f"{parsed_url.scheme}://{parsed_url.netloc}"
            resolver = A2ACardResolver(
                httpx_client,
                base_url=base_url,
                agent_card_path=parsed_url.path,
            )
            cards.append(await resolver.get_agent_card())
    return cards


async def _discover_agent_cards(app: Starlette) -> list[AgentCard]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=PUBLIC_BASE_URL,
    ) as discovery_client:
        services = await fetch_api_catalog(discovery_client, PUBLIC_BASE_URL)
        return await _resolve_catalog_cards(discovery_client, services)


def _create_lifespan(hosted_agents: Sequence[HostedAgent]) -> Lifespan[Starlette]:
    @asynccontextmanager
    async def lifespan(app: Starlette):
        cards = await _discover_agent_cards(app)
        async with AsyncExitStack() as exit_stack:
            rpc_httpx_client = httpx.AsyncClient(timeout=300.0)
            exit_stack.push_async_callback(rpc_httpx_client.aclose)
            factory = ClientFactory(
                ClientConfig(streaming=False, httpx_client=rpc_httpx_client)
            )
            peers: list[PeerAgent] = []
            for card in cards:
                client = factory.create(card)
                exit_stack.push_async_callback(client.close)
                peers.append(PeerAgent(agent_card=card, client=client))

            register_peer_tools(hosted_agents, peers)
            app.state.peer_agents = peers
            app.state.a2a_httpx_client = rpc_httpx_client
            try:
                yield
            finally:
                app.state.peer_agents = []
                app.state.a2a_httpx_client = None

    return lifespan


agent_configs = load_agent_configs(AGENTS_DIRECTORY)
hosted_agents = build_hosted_agents(agent_configs, model)
agents_by_slug = {hosted.config.slug: hosted.agent for hosted in hosted_agents}
hosting = A2AHosting()
for hosted in hosted_agents:
    hosting.register(hosted.registration)


def create_app(
    hosted_agents: Sequence[HostedAgent] = hosted_agents,
) -> Starlette:
    hosting = A2AHosting()
    for hosted in hosted_agents:
        hosting.register(hosted.registration)
    return Starlette(
        routes=hosting.routes,
        lifespan=_create_lifespan(hosted_agents),
    )


app = create_app()


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8001)
