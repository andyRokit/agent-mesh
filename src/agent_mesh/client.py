import asyncio
import re
from uuid import uuid4

import httpx
from a2a.client import ClientConfig, ClientFactory
from a2a.client.errors import A2AClientError
from a2a.types import Message, Part, Role, SendMessageRequest, StreamResponse, Task

from agent_mesh.catalog import CatalogError, fetch_api_catalog
from agent_mesh.identity import RequestProvenance

SERVER_URL = "http://127.0.0.1:8001"
DEFAULT_REQUEST_TIMEOUT = 1800.0


def _message_text(message: Message) -> str:
    return "\n".join(part.text for part in message.parts if part.text).strip()


def _task_text(task: Task) -> str:
    if task.HasField("status") and task.status.HasField("message"):
        text = _message_text(task.status.message)
        if text:
            return text

    artifact_text = [
        "\n".join(part.text for part in artifact.parts if part.text).strip()
        for artifact in task.artifacts
    ]
    text = "\n".join(value for value in artifact_text if value)
    if text:
        return text

    for message in reversed(task.history):
        if message.role == Role.ROLE_AGENT:
            text = _message_text(message)
            if text:
                return text

    raise RuntimeError("The A2A task response did not contain agent text.")


def _response_text(response: StreamResponse) -> str:
    if response.HasField("message"):
        text = _message_text(response.message)
        if text:
            return text
        raise RuntimeError("The A2A message response did not contain text.")

    if response.HasField("task"):
        return _task_text(response.task)

    raise RuntimeError("The A2A response contained neither a message nor a task.")


def _normalize_agent_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")


class AgentDiscoveryError(RuntimeError):
    """Raised when an agent cannot be discovered from the API Catalogue."""


async def invoke_agent(
    agent_name: str,
    prompt: str,
    server_url: str = SERVER_URL,
    timeout: float = DEFAULT_REQUEST_TIMEOUT,
) -> str:
    """Discover and invoke one agent through the server's API Catalogue."""
    async with httpx.AsyncClient(timeout=timeout) as httpx_client:
        try:
            catalog_services = await fetch_api_catalog(httpx_client, server_url)
        except httpx.ConnectError:
            raise
        except httpx.TimeoutException:
            raise
        except (httpx.HTTPError, CatalogError) as exc:
            raise AgentDiscoveryError(
                f"Could not retrieve the API Catalogue from {server_url}: {exc}"
            ) from exc

        agent_requests = [
            (link.title or link.href, link.href)
            for service in catalog_services
            for link in service.describedby
            if link.title or link.href
        ]
        normalized_name = _normalize_agent_name(agent_name)
        matches = [
            (name, card_url)
            for name, card_url in agent_requests
            if _normalize_agent_name(name) == normalized_name
        ]

        if not matches:
            available_names = ", ".join(name for name, _ in agent_requests)
            suffix = f" Available agents: {available_names}." if available_names else ""
            raise AgentDiscoveryError(
                f"Agent '{agent_name}' was not found in the API Catalogue.{suffix}"
            )
        if len(matches) > 1:
            names = ", ".join(name for name, _ in matches)
            raise AgentDiscoveryError(
                f"Agent name '{agent_name}' is ambiguous; matching agents: {names}."
            )

        canonical_name, card_url = matches[0]
        factory = ClientFactory(
            ClientConfig(streaming=False, httpx_client=httpx_client)
        )
        try:
            agent_client = await factory.create_from_url(
                card_url,
                relative_card_path="/",
            )
        except (A2AClientError, httpx.HTTPError) as exc:
            raise AgentDiscoveryError(
                f"Could not resolve the Agent Card for '{canonical_name}': {exc}"
            ) from exc

        request = SendMessageRequest(
            message=Message(
                message_id=str(uuid4()),
                role=Role.ROLE_USER,
                parts=[Part(text=prompt)],
                metadata=RequestProvenance.human_invocation().to_metadata(),
            )
        )
        async with agent_client:
            responses = [
                _response_text(result)
                async for result in agent_client.send_message(request)
            ]

        if not responses:
            raise RuntimeError(
                f"The A2A client received no response from {canonical_name}."
            )
        return "\n".join(response for response in responses if response)


async def main() -> None:
    async with httpx.AsyncClient(timeout=300.0) as httpx_client:
        catalog_services = await fetch_api_catalog(httpx_client, SERVER_URL)
        agent_requests = [
            (link.title or link.href, link.href)
            for service in catalog_services
            for link in service.describedby
        ]

        factory = ClientFactory(
            ClientConfig(streaming=False, httpx_client=httpx_client)
        )
        for agent_name, card_url in agent_requests:
            agent_client = await factory.create_from_url(
                card_url,
                relative_card_path="/",
            )
            async with agent_client:
                request = SendMessageRequest(
                    message=Message(
                        message_id=str(uuid4()),
                        role=Role.ROLE_USER,
                        metadata=RequestProvenance.human_invocation().to_metadata(),
                        parts=[
                            Part(
                                text=(
                                    "Independently contribute one useful idea for a "
                                    "short story about a lighthouse."
                                )
                            )
                        ],
                    )
                )
                received_response = False
                async for result in agent_client.send_message(request):
                    print(f"{agent_name} response: {_response_text(result)}")
                    received_response = True

                if not received_response:
                    raise RuntimeError(
                        f"The A2A client received no response from {agent_name}."
                    )


if __name__ == "__main__":
    asyncio.run(main())
