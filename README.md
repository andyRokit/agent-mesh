# Agent Mesh

A local proof of concept exploring communication and collaboration between independent AI agents using the official **A2A** and **MCP** protocols.

The project uses Python, Pydantic AI, Ollama and the official A2A SDK. Development and testing are performed locally on Windows.

## Project Objective

The intended system allows independent agents to collaborate without relying on a central orchestrator.

The eventual demonstration will follow this sequence:

1. Agent A creates an asset.
2. Agent B independently discovers the asset through MCP.
3. Agent B retrieves and understands the asset.
4. Agent B creates another asset based on it.

Agents communicate directly through A2A. Each agent independently connects to MCP when it needs access to shared assets.

The initial implementation deliberately uses a simple Hello World example to establish the underlying protocols before introducing multi-agent behaviour.

## Architecture

The intended architecture has three main components:

### A2A — Agent Communication

A2A provides the communication mechanism between independent agents.

Each agent will have:
- Its own identity and Agent Card.
- Its own A2A endpoint.
- Its own executor and agent logic.
- The ability to discover and communicate with other agents.

The implementation uses the official Python `a2a-sdk`.

### MCP — Shared Asset Access

MCP provides agents with a standardised way to discover and access shared project assets.

The current implementation uses the official `@modelcontextprotocol/server-filesystem` package.

- Transport: Streamable HTTP
- Endpoint: `http://127.0.0.1:8000/mcp`
- Access restricted to the selected project's assets directory.

Agents should use MCP to discover and retrieve assets rather than accessing the filesystem directly.

### Pydantic AI — Agent Execution

Pydantic AI provides the agent runtime and model integration.

The current implementation uses a locally hosted Ollama model.

A small adapter connects Pydantic AI execution to the A2A `AgentExecutor` interface.

## Current Implementation

<badge color="success">Verified</badge> **A2A Hello World**

The first end-to-end A2A interaction has been implemented and tested successfully.

The current implementation consists of:

- `server.py` — Hosts a Pydantic AI agent through an A2A endpoint.
- `client.py` — Discovers the agent through its Agent Card and sends it a message.

The server uses:
- Starlette
- Uvicorn
- `DefaultRequestHandler`
- `InMemoryTaskStore`
- The official A2A route factories

The client uses:
- `A2ACardResolver`
- `ClientFactory`
- `ClientConfig`
- The A2A asynchronous message interface

The agent responds using the local Ollama model.

### Verified interaction

The client successfully discovered the server, submitted a message, and received:

```text
Agent response: Hello! How are you today?
```

This confirms that the basic A2A discovery, communication and model-execution path works.

### Current interaction model

The executor currently publishes an immediate A2A `Message` event.

It does not explicitly create and complete a Task lifecycle. This is sufficient for the current synchronous Hello World demonstration. Task-based execution can be introduced if future requirements justify it.

## Technology Stack

| Component | Technology |
|---|---|
| Language | Python 3.11.9 |
| Package management | uv 0.13.9 |
| Agent framework | Pydantic AI 2.77.0 |
| Agent communication | A2A SDK 1.3.1 |
| Shared asset protocol | MCP 2.3.0 |
| MCP filesystem server | `@modelcontextprotocol/server-filesystem` |
| Web application | Starlette 1.10.0 |
| ASGI server | Uvicorn 0.55.0 |
| HTTP client | HTTPX 0.29.0 |
| Local model runtime | Ollama 0.40.19 |
| Local model | `qwen3.5-9b-8k:latest` |

### Development environment

The project is developed on Windows 11 using VS Code and GitHub Copilot.

Hardware used for local model execution:

- NVIDIA GTX 1070
- 8 GB VRAM

The model is accessed through Ollama's OpenAI-compatible endpoint:

`http://localhost:11434/v1`

## Running the Current A2A Demonstration

The following assumes the project dependencies have already been installed using uv and that Ollama is running with the configured model available.

### 1. Start the A2A server

From the project directory:

```powershell
uv run python server.py
```

The server listens on:

`http://127.0.0.1:8001`

Its A2A JSON-RPC endpoint is:

`http://127.0.0.1:8001/a2a`

The Agent Card is available at:

`http://127.0.0.1:8001/.well-known/agent-card.json`

### 2. Run the client

Open another PowerShell terminal in the project directory:

```powershell
uv run python client.py
```

The client retrieves the Agent Card, establishes an A2A connection and submits a test message.

Expected output:

```text
Agent response: Hello! How are you today?
```

## Running the MCP Filesystem Server

The MCP filesystem server runs independently of the A2A server.

For the current test project, start it in a separate PowerShell terminal:

```powershell
$assets = Join-Path $PWD "workspace\projects\story-01\assets"

$env:HOST = "127.0.0.1"
$env:PORT = "8000"

npx.cmd -y @modelcontextprotocol/server-filesystem --transport streamable-http $assets
```

The server exposes the selected assets directory through MCP.

MCP connectivity, tool discovery, resource discovery and file operations have been independently tested. Pydantic AI has also successfully used the MCP filesystem tools to discover and retrieve file contents.

The MCP server is not yet integrated into the current A2A Hello World agent.

## Design Principles

The following principles guide further development:

1. **Independent agents:** Agents should be independently addressable and capable of communicating directly.
2. **No central orchestrator:** Agent collaboration should emerge from direct agent-to-agent communication.
3. **MCP for shared assets:** Agents should discover and access shared assets through MCP.
4. **Filesystem as source of truth:** Shared assets live in the project filesystem, not shared in-memory application state.
5. **Minimal custom infrastructure:** Prefer official protocol implementations and framework capabilities.
6. **Incremental development:** Establish and test each capability before building on it.
7. **Local first:** Develop and validate the system locally before considering deployment infrastructure.

## Current Limitations

The current implementation is an initial proof of concept, not a complete multi-agent system.

Not yet implemented:

- Multiple independently addressable A2A agents.
- Agent-to-agent discovery and communication.
- Dynamic delegation between agents.
- MCP integration within the A2A agent execution flow.
- Agent creation and retrieval of shared project assets.
- Project-level CLI for selecting an entry-point agent.
- Persistent execution history.

These are future development objectives, not existing capabilities.

## Next Development Objective

Extend the successful single-agent A2A implementation to support two independent agents.

The next milestone should demonstrate:

1. Two agents running at independently addressable A2A endpoints.
2. Each agent exposing its own Agent Card.
3. One agent discovering the other.
4. One agent sending a request directly to the other.
5. Both agents retaining their own execution logic.

MCP integration and shared asset collaboration will follow once direct multi-agent communication is established.

---

*This README describes the current verified implementation and agreed architectural direction. Future capabilities are explicitly identified as planned rather than completed.*