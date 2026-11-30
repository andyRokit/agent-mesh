import asyncio
import re
from pathlib import Path
from urllib.parse import quote

from pydantic_ai.mcp import MCPToolset


async def main() -> None:
    async with MCPToolset("http://127.0.0.1:8000/mcp") as toolset:
        resources = await toolset.list_resources()
        print("Available resources:")
        print(resources)

        templates = await toolset.list_resource_templates()
        print("\nAvailable resource templates:")
        print(templates)

        file_template = next(
            (template for template in templates if template.name == "file"), None
        )
        if file_template is None:
            raise RuntimeError("The MCP server did not expose a 'file' resource template")

        variable = re.search(
            r"\{(\+?)([A-Za-z_][A-Za-z0-9_]*)\}", file_template.uri_template
        )
        if variable is None:
            raise RuntimeError("The 'file' resource template has no expandable variable")

        file_path = (
            Path(__file__).absolute().parent.parent
            / "workspace"
            / "projects"
            / "story-01"
            / "assets"
            / "mcp-test"
            / "hello.txt"
        ).as_posix()
        if re.match(r"^[A-Za-z]:/", file_path):
            file_path = f"/{file_path}"

        safe_chars = "/:" if variable.group(1) == "+" else ""
        resource_uri = file_template.uri_template.replace(
            variable.group(0), quote(file_path, safe=safe_chars), 1
        )

        print("\nConstructed resource URI:")
        print(resource_uri)
        contents = await toolset.read_resource(resource_uri)
        print("\nResource contents:")
        print(contents)


if __name__ == "__main__":
    asyncio.run(main())
