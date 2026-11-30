import asyncio
import sys
from pathlib import Path

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client as streamablehttp_client


async def main() -> None:
    server_url = "http://127.0.0.1:8000/mcp"
    assets_directory = str(
        Path(__file__).resolve().parents[1]
        / "workspace"
        / "projects"
        / "story-01"
        / "assets"
    )

    async with streamablehttp_client(server_url) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()

            tools_result = await session.list_tools()
            print("Available tools:")
            for tool in tools_result.tools:
                print(f"- {tool.name}: {tool.description or 'No description'}")

            resources_result = await session.list_resources()
            print("\nAvailable resources:")
            for resource in resources_result.resources:
                print(
                    f"- {resource.name or resource.uri}: "
                    f"{resource.description or 'No description'} "
                    f"(URI: {resource.uri})"
                )

            templates_result = await session.list_resource_templates()
            print("\nAvailable resource templates:")
            for template in templates_result.resource_templates:
                print(
                    f"- {template.name or template.uri_template}: "
                    f"{template.description or 'No description'} "
                    f"(URI template: {template.uri_template})"
                )

            test_directory = f"{assets_directory}\\mcp-test"
            await session.call_tool("create_directory", {"path": test_directory})

            test_file = f"{test_directory}\\hello.txt"
            await session.call_tool(
                "write_file",
                {
                    "path": test_file,
                    "content": "Hello from a shared MCP asset!",
                },
            )

            directory_result = await session.call_tool(
                "list_directory", {"path": test_directory}
            )
            print("\nDirectory listing:")
            discovered_file = None
            for content in directory_result.content:
                if hasattr(content, "text"):
                    print(content.text)
                    for line in content.text.splitlines():
                        if "hello.txt" in line:
                            discovered_file = f"{test_directory}\\hello.txt"
                            break
                if discovered_file:
                    break

            if discovered_file is None:
                raise RuntimeError("MCP list_directory did not discover hello.txt")

            resource_uri = f"file:///{discovered_file.replace(chr(92), '/')}"
            resource = await session.read_resource(resource_uri)
            print("\nReturned resource contents:")
            for content in resource.contents:
                if hasattr(content, "text"):
                    print(content.text)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as exc:
        print(f"MCP filesystem diagnostic failed: {exc!r}", file=sys.stderr)
        raise
