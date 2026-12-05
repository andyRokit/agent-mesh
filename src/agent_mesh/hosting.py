from dataclasses import dataclass
from urllib.parse import urljoin

from a2a.server.request_handlers import RequestHandler
from a2a.server.routes.agent_card_routes import create_agent_card_routes
from a2a.server.routes.jsonrpc_routes import create_jsonrpc_routes
from a2a.types import AgentCard
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import BaseRoute, Route


API_CATALOG_PATH = "/.well-known/api-catalog"
API_CATALOG_MEDIA_TYPE = (
    'application/linkset+json; profile="https://www.rfc-editor.org/info/rfc9727"'
)


@dataclass(frozen=True)
class AgentRegistration:
    agent_card: AgentCard
    request_handler: RequestHandler
    agent_card_url: str
    rpc_url: str


class A2AHosting:
    def __init__(self) -> None:
        self._registrations: list[AgentRegistration] = []

    def register(self, registration: AgentRegistration) -> None:
        self._registrations.append(registration)

    def api_catalog(self, base_url: str) -> dict[str, list[dict[str, object]]]:
        return {
            "linkset": [
                {
                    "anchor": urljoin(base_url, registration.rpc_url),
                    "describedby": [
                        {
                            "href": urljoin(base_url, registration.agent_card_url),
                            "title": registration.agent_card.name,
                        }
                    ],
                }
                for registration in self._registrations
            ]
        }

    async def _api_catalog_response(self, request: Request) -> Response:
        headers = {"Link": f'<{API_CATALOG_PATH}>; rel="api-catalog"'}
        if request.method == "HEAD":
            return Response(
                status_code=200,
                media_type=API_CATALOG_MEDIA_TYPE,
                headers=headers,
            )
        return JSONResponse(
            self.api_catalog(str(request.base_url)),
            media_type=API_CATALOG_MEDIA_TYPE,
            headers=headers,
        )

    @property
    def routes(self) -> list[BaseRoute]:
        routes: list[BaseRoute] = [
            Route(
                API_CATALOG_PATH,
                self._api_catalog_response,
                methods=["GET"],
            )
        ]
        for registration in self._registrations:
            routes.extend(
                create_agent_card_routes(
                    registration.agent_card,
                    card_url=registration.agent_card_url,
                )
            )
            routes.extend(
                create_jsonrpc_routes(
                    registration.request_handler,
                    rpc_url=registration.rpc_url,
                )
            )
        return routes
