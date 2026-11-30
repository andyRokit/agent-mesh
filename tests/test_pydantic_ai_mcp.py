import asyncio

from pydantic_ai import Agent
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.models.ollama import OllamaModel
from pydantic_ai.providers.ollama import OllamaProvider


async def main() -> None:
    provider = OllamaProvider(base_url="http://localhost:11434/v1")
    model = OllamaModel("qwen3.5-9b-8k:latest", provider=provider)

    async with MCPToolset("http://127.0.0.1:8000/mcp") as toolset:
        agent = Agent(
            model,
            toolsets=[toolset],
            instructions=(
                "Use the available MCP filesystem tools to complete the request. "
                "Report only the file contents returned by the filesystem."
            ),
        )

        result = await agent.run(
            "Independently discover the existing file mcp-test/hello.txt "
            "within the MCP filesystem server's allowed directories, retrieve "
            "its contents using the available MCP filesystem tools, and report "
            "the contents accurately."
        )
        print(result.output)

        print("\n--- Agent execution history ---")
        for message in result.all_messages():
            print(message)


if __name__ == "__main__":
    asyncio.run(main())
