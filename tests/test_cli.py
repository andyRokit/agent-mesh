import asyncio
import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import AsyncMock, patch

import httpx
from google.protobuf.json_format import MessageToDict
from a2a.client.errors import A2AClientError

from agent_mesh import cli
from agent_mesh import client as a2a_client
from agent_mesh.catalog import CatalogLink, CatalogService
from agent_mesh.identity import RequestProvenance


class _FakeA2AClient:
    def __init__(self) -> None:
        self.closed = False
        self.request: object | None = None

    async def __aenter__(self) -> "_FakeA2AClient":
        return self

    async def __aexit__(self, *_args: object) -> None:
        self.closed = True

    async def send_message(self, request: object):
        self.request = request
        yield object()


class AgentMeshCliTest(unittest.TestCase):
    def test_invoke_parses_defaults_and_displays_response(self) -> None:
        output = io.StringIO()
        with (
            patch.object(
                cli,
                "invoke_agent",
                new=AsyncMock(return_value="A vivid response."),
            ) as invoke,
            redirect_stdout(output),
        ):
            result = cli.main(
                ["invoke", "director", "Develop a story concept."]
            )

        self.assertEqual(result, 0)
        invoke.assert_awaited_once_with(
            "director",
            "Develop a story concept.",
            server_url=a2a_client.SERVER_URL,
            timeout=a2a_client.DEFAULT_REQUEST_TIMEOUT,
        )
        self.assertEqual(
            output.getvalue(),
            "Invoking agent: director\n\nResponse:\n\nA vivid response.\n",
        )

    def test_invoke_accepts_server_url_and_timeout_overrides(self) -> None:
        with patch.object(
            cli, "invoke_agent", new=AsyncMock(return_value="Done.")
        ) as invoke, redirect_stdout(io.StringIO()):
            result = cli.main(
                [
                    "invoke",
                    "narrator",
                    "Write a scene.",
                    "--server-url",
                    "http://localhost:9000",
                    "--timeout",
                    "45",
                ]
            )

        self.assertEqual(result, 0)
        invoke.assert_awaited_once_with(
            "narrator",
            "Write a scene.",
            server_url="http://localhost:9000",
            timeout=45.0,
        )

    def test_discovery_error_is_reported_with_nonzero_exit(self) -> None:
        output = io.StringIO()
        errors = io.StringIO()
        with (
            patch.object(
                cli,
                "invoke_agent",
                new=AsyncMock(
                    side_effect=a2a_client.AgentDiscoveryError(
                        "Agent 'unknown' was not found."
                    )
                ),
            ),
            redirect_stdout(output),
            redirect_stderr(errors),
        ):
            result = cli.main(["invoke", "unknown", "Prompt"])

        self.assertEqual(result, 1)
        self.assertEqual(output.getvalue(), "Invoking agent: unknown\n")
        self.assertIn("Agent discovery failed:", errors.getvalue())
        self.assertIn("was not found", errors.getvalue())

    def test_timeout_is_reported_with_nonzero_exit(self) -> None:
        errors = io.StringIO()
        with (
            patch.object(
                cli,
                "invoke_agent",
                new=AsyncMock(side_effect=asyncio.TimeoutError),
            ),
            redirect_stdout(io.StringIO()),
            redirect_stderr(errors),
        ):
            result = cli.main(
                ["invoke", "director", "Prompt", "--timeout", "12"]
            )

        self.assertEqual(result, 1)
        self.assertIn("Request timed out after 12 seconds.", errors.getvalue())

    def test_invocation_error_is_reported_with_nonzero_exit(self) -> None:
        errors = io.StringIO()
        with (
            patch.object(
                cli,
                "invoke_agent",
                new=AsyncMock(side_effect=A2AClientError("request rejected")),
            ),
            redirect_stdout(io.StringIO()),
            redirect_stderr(errors),
        ):
            result = cli.main(["invoke", "director", "Prompt"])

        self.assertEqual(result, 1)
        self.assertIn("Agent invocation failed: request rejected", errors.getvalue())

    def test_rejects_non_positive_or_non_finite_timeout(self) -> None:
        for value in ("0", "-1", "nan", "inf"):
            with (
                self.subTest(value=value),
                self.assertRaises(SystemExit) as error,
                redirect_stderr(io.StringIO()),
            ):
                cli.main(["invoke", "director", "Prompt", "--timeout", value])
            self.assertEqual(error.exception.code, 2)

    def test_connection_error_is_reported_with_nonzero_exit(self) -> None:
        errors = io.StringIO()
        with (
            patch.object(
                cli,
                "invoke_agent",
                new=AsyncMock(
                    side_effect=httpx.ConnectError("connection refused")
                ),
            ),
            redirect_stdout(io.StringIO()),
            redirect_stderr(errors),
        ):
            result = cli.main(["invoke", "director", "Prompt"])

        self.assertEqual(result, 1)
        self.assertIn("Could not connect to the Agent Mesh server", errors.getvalue())


class AgentInvocationTest(unittest.IsolatedAsyncioTestCase):
    async def test_discovers_normalized_name_and_sends_only_requested_prompt(self) -> None:
        director_url = "http://mesh.test/director/.well-known/agent-card.json"
        architect_url = "http://mesh.test/story-architect/.well-known/agent-card.json"
        services = [
            CatalogService(
                anchor="http://mesh.test/director/a2a",
                describedby=(CatalogLink(href=director_url, title="Director"),),
            ),
            CatalogService(
                anchor="http://mesh.test/story-architect/a2a",
                describedby=(
                    CatalogLink(href=architect_url, title="Story Architect"),
                ),
            ),
        ]
        fake_agent = _FakeA2AClient()

        with (
            patch.object(
                a2a_client,
                "fetch_api_catalog",
                new=AsyncMock(return_value=services),
            ) as fetch_catalog,
            patch.object(a2a_client, "ClientFactory") as factory_class,
            patch.object(
                a2a_client, "_response_text", return_value="Three concepts."
            ),
        ):
            factory_class.return_value.create_from_url = AsyncMock(
                return_value=fake_agent
            )
            response = await a2a_client.invoke_agent(
                "story_architect",
                "Create three mystery concepts.",
                server_url="http://mesh.test",
                timeout=60,
            )

        self.assertEqual(response, "Three concepts.")
        fetch_catalog.assert_awaited_once()
        httpx_client, server_url = fetch_catalog.await_args.args
        self.assertEqual(server_url, "http://mesh.test")
        self.assertTrue(httpx_client.is_closed)
        factory_class.return_value.create_from_url.assert_awaited_once_with(
            architect_url,
            relative_card_path="/",
        )
        factory_class.assert_called_once()
        config = factory_class.call_args.args[0]
        self.assertFalse(config.streaming)
        self.assertIs(config.httpx_client, httpx_client)
        self.assertTrue(fake_agent.closed)
        request = fake_agent.request
        self.assertEqual(
            request.message.parts[0].text,
            "Create three mystery concepts.",
        )
        self.assertEqual(
            MessageToDict(request.message.metadata),
            RequestProvenance.human_invocation().to_metadata(),
        )

    async def test_reports_missing_and_ambiguous_names(self) -> None:
        services = [
            CatalogService(
                anchor="http://mesh.test/one/a2a",
                describedby=(
                    CatalogLink(href="http://mesh.test/one/card", title="Story Architect"),
                ),
            ),
            CatalogService(
                anchor="http://mesh.test/two/a2a",
                describedby=(
                    CatalogLink(href="http://mesh.test/two/card", title="Story-Architect"),
                ),
            ),
        ]
        with patch.object(
            a2a_client,
            "fetch_api_catalog",
            new=AsyncMock(return_value=services),
        ):
            with self.assertRaisesRegex(
                a2a_client.AgentDiscoveryError, "ambiguous"
            ):
                await a2a_client.invoke_agent("story_architect", "Prompt")

            with self.assertRaisesRegex(
                a2a_client.AgentDiscoveryError, "was not found"
            ):
                await a2a_client.invoke_agent("narrator", "Prompt")


if __name__ == "__main__":
    unittest.main()
