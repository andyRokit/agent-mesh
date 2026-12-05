import argparse
import asyncio
import math
import sys
from collections.abc import Sequence

import httpx
from a2a.client.errors import A2AClientError, A2AClientTimeoutError

from agent_mesh.client import (
    DEFAULT_REQUEST_TIMEOUT,
    SERVER_URL,
    AgentDiscoveryError,
    invoke_agent,
)


def _positive_timeout(value: str) -> float:
    try:
        timeout = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("timeout must be a positive number") from exc
    if not math.isfinite(timeout) or timeout <= 0:
        raise argparse.ArgumentTypeError("timeout must be a positive number")
    return timeout


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agent-mesh")
    commands = parser.add_subparsers(dest="command", required=True)
    invoke_parser = commands.add_parser(
        "invoke",
        help="send a prompt to one agent",
        description="Discover an agent from the API Catalogue and invoke it.",
    )
    invoke_parser.add_argument("agent_name", help="configured agent name")
    invoke_parser.add_argument("prompt", help="prompt to send to the agent")
    invoke_parser.add_argument(
        "--server-url",
        default=SERVER_URL,
        help=f"Agent Mesh server URL (default: {SERVER_URL})",
    )
    invoke_parser.add_argument(
        "--timeout",
        type=_positive_timeout,
        default=DEFAULT_REQUEST_TIMEOUT,
        help=(
            "request timeout in seconds "
            f"(default: {DEFAULT_REQUEST_TIMEOUT:g})"
        ),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    print(f"Invoking agent: {args.agent_name}")

    try:
        response = asyncio.run(
            invoke_agent(
                args.agent_name,
                args.prompt,
                server_url=args.server_url,
                timeout=args.timeout,
            )
        )
    except (asyncio.TimeoutError, httpx.TimeoutException, A2AClientTimeoutError):
        print(
            f"Request timed out after {args.timeout:g} seconds.",
            file=sys.stderr,
        )
        return 1
    except httpx.ConnectError as exc:
        print(
            f"Could not connect to the Agent Mesh server at "
            f"{args.server_url}: {exc}",
            file=sys.stderr,
        )
        return 1
    except AgentDiscoveryError as exc:
        print(f"Agent discovery failed: {exc}", file=sys.stderr)
        return 1
    except (A2AClientError, httpx.HTTPError, RuntimeError) as exc:
        print(f"Agent invocation failed: {exc}", file=sys.stderr)
        return 1

    print("\nResponse:\n")
    print(response)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
