import uvicorn
from pydantic_ai import Agent
from pydantic_ai.models.ollama import OllamaModel
from pydantic_ai.providers.ollama import OllamaProvider
from starlette.applications import Starlette

from a2a.server.agent_execution import AgentExecutor
from a2a.server.events.event_queue import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes.agent_card_routes import create_agent_card_routes
from a2a.server.routes.jsonrpc_routes import create_jsonrpc_routes
from a2a.server.tasks import TaskUpdater
from a2a.server.tasks.inmemory_task_store import InMemoryTaskStore
from a2a.server.agent_execution.context import RequestContext
from a2a.types import (
    AgentCapabilities,
    AgentCard,
    AgentInterface,
    AgentSkill,
    Part,
)
from a2a.utils.constants import PROTOCOL_VERSION_CURRENT

model = OllamaModel(
    "qwen3.5-9b-8k:latest",
    provider=OllamaProvider(base_url="http://localhost:11434/v1"),
)
agent = Agent(model, instructions="Answer user messages clearly and concisely.")

agent_card = AgentCard(
    name="Ollama Hello World",
    description="A minimal A2A agent backed by local Ollama.",
    version="1.0.0",
    supported_interfaces=[
        AgentInterface(
            url="http://127.0.0.1:8001/a2a",
            protocol_binding="JSONRPC",
            protocol_version=PROTOCOL_VERSION_CURRENT,
        )
    ],
    capabilities=AgentCapabilities(),
    default_input_modes=["text/plain"],
    default_output_modes=["text/plain"],
    skills=[
        AgentSkill(
            id="hello-world",
            name="Hello World",
            description="Responds to a user's message.",
            tags=["hello", "chat"],
        )
    ],
)


class OllamaAgentExecutor(AgentExecutor):
    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        task_id = context.task_id
        context_id = context.context_id
        if task_id is None or context_id is None:
            raise RuntimeError("The A2A request context is missing task or context IDs.")

        result = await agent.run(context.get_user_input())
        updater = TaskUpdater(event_queue, task_id, context_id)
        reply = updater.new_agent_message([Part(text=result.output)])
        await event_queue.enqueue_event(reply)

    async def cancel(
        self, context: RequestContext, event_queue: EventQueue
    ) -> None:
        del context, event_queue


request_handler = DefaultRequestHandler(
    agent_executor=OllamaAgentExecutor(),
    task_store=InMemoryTaskStore(),
    agent_card=agent_card,
)

app = Starlette(
    routes=[
        *create_agent_card_routes(agent_card),
        *create_jsonrpc_routes(request_handler, rpc_url="/a2a"),
    ]
)


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8001)
