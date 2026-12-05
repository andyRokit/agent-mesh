import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import AsyncMock, call, patch

from agent_mesh import client as a2a_client
from agent_mesh.catalog import CatalogLink, CatalogService


class _FakeA2AClient:
    async def __aenter__(self) -> "_FakeA2AClient":
        return self

    async def __aexit__(self, *_args: object) -> None:
        return None

    async def send_message(self, _request: object):
        yield object()


class A2AClientDiscoveryTest(unittest.IsolatedAsyncioTestCase):
    async def test_discovers_card_urls_and_passes_them_to_sdk(self) -> None:
        director_url = (
            "http://127.0.0.1:8001/director/"
            ".well-known/agent-card.json"
        )
        architect_url = (
            "http://127.0.0.1:8001/story-architect/"
            ".well-known/agent-card.json"
        )
        narrator_url = (
            "http://127.0.0.1:8001/narrator/"
            ".well-known/agent-card.json"
        )
        catalog_services = [
            CatalogService(
                anchor="http://127.0.0.1:8001/director/a2a",
                describedby=(
                    CatalogLink(href=director_url, title="Director"),
                ),
            ),
            CatalogService(
                anchor="http://127.0.0.1:8001/story-architect/a2a",
                describedby=(
                    CatalogLink(href=architect_url, title="Story Architect"),
                ),
            ),
            CatalogService(
                anchor="http://127.0.0.1:8001/narrator/a2a",
                describedby=(
                    CatalogLink(href=narrator_url, title="Narrator"),
                ),
            ),
        ]
        factory_clients = [
            _FakeA2AClient(),
            _FakeA2AClient(),
            _FakeA2AClient(),
        ]
        output = io.StringIO()

        with (
            patch.object(
                a2a_client,
                "fetch_api_catalog",
                new=AsyncMock(return_value=catalog_services),
            ) as fetch_catalog,
            patch.object(a2a_client, "ClientFactory") as factory_class,
            patch.object(a2a_client, "_response_text", return_value="response"),
            redirect_stdout(output),
        ):
            factory_class.return_value.create_from_url = AsyncMock(
                side_effect=factory_clients
            )
            await a2a_client.main()

        fetch_catalog.assert_awaited_once()
        httpx_client, server_url = fetch_catalog.await_args.args
        self.assertEqual(server_url, a2a_client.SERVER_URL)
        factory_class.return_value.create_from_url.assert_has_awaits(
            [
                call(director_url, relative_card_path="/"),
                call(architect_url, relative_card_path="/"),
                call(narrator_url, relative_card_path="/"),
            ]
        )
        factory_class.assert_called_once()
        config = factory_class.call_args.args[0]
        self.assertFalse(config.streaming)
        self.assertIs(config.httpx_client, httpx_client)
        self.assertEqual(
            output.getvalue(),
            "Director response: response\n"
            "Story Architect response: response\n"
            "Narrator response: response\n",
        )

    async def test_invokes_cards_with_titles_not_known_to_the_client(self) -> None:
        card_url = "http://127.0.0.1:8001/new-agent/.well-known/agent-card.json"
        services = [
            CatalogService(
                anchor="http://127.0.0.1:8001/new-agent/a2a",
                describedby=(CatalogLink(href=card_url, title="New Agent"),),
            )
        ]
        with (
            patch.object(
                a2a_client,
                "fetch_api_catalog",
                new=AsyncMock(return_value=services),
            ),
            patch.object(a2a_client, "ClientFactory") as factory_class,
            patch.object(a2a_client, "_response_text", return_value="response"),
            patch("builtins.print") as print_mock,
        ):
            factory_class.return_value.create_from_url = AsyncMock(
                return_value=_FakeA2AClient()
            )
            await a2a_client.main()

        factory_class.return_value.create_from_url.assert_awaited_once_with(
            card_url,
            relative_card_path="/",
        )
        print_mock.assert_called_once_with("New Agent response: response")


if __name__ == "__main__":
    unittest.main()
