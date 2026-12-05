import asyncio
import unittest

import httpx
from starlette.applications import Starlette

from agent_mesh import server
from agent_mesh.hosting import A2AHosting


class ApiCatalogTest(unittest.TestCase):
    def test_empty_catalog(self) -> None:
        self.assertEqual(
            A2AHosting().api_catalog("https://example.test/"),
            {"linkset": []},
        )

    def test_catalog_for_one_registered_agent(self) -> None:
        base_url = "https://example.test/"
        hosting = A2AHosting()
        hosting.register(server.hosted_agents[0].registration)

        self.assertEqual(
            hosting.api_catalog(base_url),
            {
                "linkset": [
                    {
                        "anchor": f"{base_url}director/a2a",
                        "describedby": [
                            {
                                "href": (
                                    f"{base_url}director/.well-known/agent-card.json"
                                ),
                                "title": "Director",
                            }
                        ],
                    }
                ]
            },
        )

    def test_catalog_for_multiple_registered_agents(self) -> None:
        base_url = "https://example.test/"
        hosting = A2AHosting()
        for hosted in server.hosted_agents:
            hosting.register(hosted.registration)

        self.assertEqual(
            hosting.api_catalog(base_url),
            {
                "linkset": [
                    {
                        "anchor": f"{base_url}director/a2a",
                        "describedby": [
                            {
                                "href": (
                                    f"{base_url}director/.well-known/agent-card.json"
                                ),
                                "title": "Director",
                            }
                        ],
                    },
                    {
                        "anchor": f"{base_url}narrator/a2a",
                        "describedby": [
                            {
                                "href": (
                                    f"{base_url}narrator/.well-known/agent-card.json"
                                ),
                                "title": "Narrator",
                            }
                        ],
                    },
                    {
                        "anchor": f"{base_url}story-architect/a2a",
                        "describedby": [
                            {
                                "href": (
                                    f"{base_url}story-architect/.well-known/agent-card.json"
                                ),
                                "title": "Story Architect",
                            }
                        ],
                    },
                ]
            },
        )


class A2AHostingTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.hosting = A2AHosting()
        for hosted in server.hosted_agents:
            self.hosting.register(hosted.registration)

    def test_registers_multiple_agents_and_generates_routes(self) -> None:
        self.assertEqual(
            [route.path for route in self.hosting.routes],
            [
                "/.well-known/api-catalog",
                "/director/.well-known/agent-card.json",
                "/director/a2a",
                "/narrator/.well-known/agent-card.json",
                "/narrator/a2a",
                "/story-architect/.well-known/agent-card.json",
                "/story-architect/a2a",
            ],
        )

    async def test_each_agent_card_advertises_its_rpc_endpoint(self) -> None:
        app = Starlette(routes=self.hosting.routes)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            card_responses = await asyncio.gather(
                client.get("/director/.well-known/agent-card.json"),
                client.get("/narrator/.well-known/agent-card.json"),
                client.get("/story-architect/.well-known/agent-card.json"),
            )

        cards = [response.json() for response in card_responses]
        self.assertTrue(
            all(response.status_code == 200 for response in card_responses)
        )
        self.assertEqual(
            [card["name"] for card in cards],
            ["Director", "Narrator", "Story Architect"],
        )
        self.assertEqual(
            [card["supportedInterfaces"][0]["url"] for card in cards],
            [
                "http://127.0.0.1:8001/director/a2a",
                "http://127.0.0.1:8001/narrator/a2a",
                "http://127.0.0.1:8001/story-architect/a2a",
            ],
        )
        self.assertTrue(all(card["description"] for card in cards))
        self.assertEqual(
            [
                [
                    (
                        skill["id"],
                        skill["name"],
                        skill["description"],
                        skill["tags"],
                    )
                    for skill in card["skills"]
                ]
                for card in cards
            ],
            [
                [
                    (
                        "story-direction",
                        "Story Direction",
                        "Oversees creative direction, evaluates story concepts "
                        "and guides the storytelling process.",
                        ["storytelling", "creative-direction", "story-evaluation"],
                    )
                ],
                [
                    (
                        "narrative-writing",
                        "Narrative Writing",
                        "Transforms story concepts into engaging, immersive "
                        "narrative prose.",
                        ["storytelling", "prose", "scenes", "chapters"],
                    )
                ],
                [
                    (
                        "story-architecture",
                        "Story Architecture",
                        "Develops story concepts, characters, settings and plot "
                        "foundations.",
                        [
                            "storytelling",
                            "story-concepts",
                            "characters",
                            "worldbuilding",
                        ],
                    )
                ],
            ],
        )

    async def test_api_catalog_route_returns_linkset_json(self) -> None:
        app = Starlette(routes=self.hosting.routes)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            response = await client.get("/.well-known/api-catalog")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.headers["content-type"],
            'application/linkset+json; profile="https://www.rfc-editor.org/info/rfc9727"',
        )
        self.assertEqual(
            response.json(),
            self.hosting.api_catalog("http://testserver/"),
        )

    async def test_api_catalog_head_response_advertises_catalog(self) -> None:
        app = Starlette(routes=self.hosting.routes)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            response = await client.head("/.well-known/api-catalog")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"")
        self.assertEqual(
            response.headers["link"],
            '</.well-known/api-catalog>; rel="api-catalog"',
        )


if __name__ == "__main__":
    unittest.main()
