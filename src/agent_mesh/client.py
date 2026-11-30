import asyncio
from uuid import uuid4

import httpx
from a2a.client import A2ACardResolver, ClientConfig, ClientFactory
from a2a.types import Message, Part, Role, SendMessageRequest, StreamResponse, Task

SERVER_URL = "http://127.0.0.1:8001"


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


async def main() -> None:
    async with httpx.AsyncClient(timeout=300.0) as httpx_client:
        resolver = A2ACardResolver(httpx_client, base_url=SERVER_URL)
        card = await resolver.get_agent_card()

        client = ClientFactory(
            ClientConfig(streaming=False, httpx_client=httpx_client)
        ).create(card)
        async with client:
            request = SendMessageRequest(
                message=Message(
                    message_id=str(uuid4()),
                    role=Role.ROLE_USER,
                    parts=[Part(text="Say hello in one short sentence.")],
                )
            )
            received_response = False
            async for result in client.send_message(request):
                print(f"Agent response: {_response_text(result)}")
                received_response = True

            if not received_response:
                raise RuntimeError("The A2A client received no response.")


if __name__ == "__main__":
    asyncio.run(main())
