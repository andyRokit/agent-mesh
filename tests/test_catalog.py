import unittest

import httpx

from agent_mesh.catalog import (
    CatalogError,
    CatalogLink,
    CatalogService,
    fetch_api_catalog,
)
from agent_mesh.hosting import API_CATALOG_PATH


class ApiCatalogRetrievalTest(unittest.IsolatedAsyncioTestCase):
    async def test_retrieves_and_parses_multiple_services(self) -> None:
        peer_url = "https://peer.example.test/"
        payload = {
            "linkset": [
                {
                    "anchor": "https://peer.example.test/director/a2a",
                    "describedby": [
                        {
                            "href": (
                                "https://peer.example.test/director/"
                                ".well-known/agent-card.json"
                            ),
                            "title": "Director",
                        },
                        {"href": "https://peer.example.test/docs"},
                    ],
                },
                {
                    "anchor": "https://peer.example.test/story-architect/a2a",
                    "describedby": [
                        {
                            "href": (
                                "https://peer.example.test/story-architect/"
                                ".well-known/agent-card.json"
                            ),
                            "title": "Story Architect",
                        }
                    ],
                },
            ]
        }
        requested_urls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requested_urls.append(str(request.url))
            return httpx.Response(200, json=payload)

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as client:
            services = await fetch_api_catalog(client, peer_url)

        self.assertEqual(
            requested_urls,
            [f"{peer_url.rstrip('/')}{API_CATALOG_PATH}"],
        )
        self.assertEqual(
            services,
            [
                CatalogService(
                    anchor="https://peer.example.test/director/a2a",
                    describedby=(
                        CatalogLink(
                            href=(
                                "https://peer.example.test/director/"
                                ".well-known/agent-card.json"
                            ),
                            title="Director",
                        ),
                        CatalogLink(href="https://peer.example.test/docs"),
                    ),
                ),
                CatalogService(
                    anchor="https://peer.example.test/story-architect/a2a",
                    describedby=(
                        CatalogLink(
                            href=(
                                "https://peer.example.test/story-architect/"
                                ".well-known/agent-card.json"
                            ),
                            title="Story Architect",
                        ),
                    ),
                ),
            ],
        )

    async def test_rejects_malformed_json_and_linkset_structures(self) -> None:
        invalid_responses = [
            httpx.Response(200, content=b"{"),
            httpx.Response(200, json=[]),
            httpx.Response(200, json={}),
            httpx.Response(200, json={"linkset": {}}),
            httpx.Response(200, json={"linkset": [None]}),
            httpx.Response(200, json={"linkset": [{"describedby": []}]}),
            httpx.Response(
                200,
                json={"linkset": [{"anchor": "/a2a", "describedby": {}}]},
            ),
            httpx.Response(
                200,
                json={
                    "linkset": [
                        {"anchor": "/a2a", "describedby": [{"title": "No href"}]}
                    ]
                },
            ),
            httpx.Response(
                200,
                json={
                    "linkset": [
                        {
                            "anchor": "/a2a",
                            "describedby": [{"href": "/card", "title": 3}],
                        }
                    ]
                },
            ),
        ]

        for response in invalid_responses:
            with self.subTest(response=response):
                async with httpx.AsyncClient(
                    transport=httpx.MockTransport(
                        lambda _request, response=response: response
                    )
                ) as client:
                    with self.assertRaises(CatalogError):
                        await fetch_api_catalog(client, "https://peer.example.test")

    async def test_raises_for_http_error_responses(self) -> None:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _request: httpx.Response(503, text="Unavailable")
            )
        ) as client:
            with self.assertRaises(httpx.HTTPStatusError):
                await fetch_api_catalog(client, "https://peer.example.test")

    async def test_accepts_an_empty_linkset(self) -> None:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _request: httpx.Response(200, json={"linkset": []})
            )
        ) as client:
            services = await fetch_api_catalog(
                client,
                "https://peer.example.test",
            )

        self.assertEqual(services, [])


if __name__ == "__main__":
    unittest.main()
