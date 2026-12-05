from dataclasses import dataclass
from urllib.parse import urljoin

import httpx

from agent_mesh.hosting import API_CATALOG_PATH


@dataclass(frozen=True)
class CatalogLink:
    href: str
    title: str | None = None


@dataclass(frozen=True)
class CatalogService:
    anchor: str
    describedby: tuple[CatalogLink, ...]


class CatalogError(ValueError):
    """Raised when an API Catalogue response is not a valid Linkset."""


async def fetch_api_catalog(
    client: httpx.AsyncClient,
    peer_base_url: str,
) -> list[CatalogService]:
    """Fetch and parse the API Catalogue exposed by a peer."""
    catalog_url = urljoin(peer_base_url, API_CATALOG_PATH)
    response = await client.get(catalog_url)
    response.raise_for_status()

    try:
        payload = response.json()
    except ValueError as exc:
        raise CatalogError("API Catalogue response is not valid JSON") from exc

    if not isinstance(payload, dict):
        raise CatalogError("API Catalogue JSON must be an object")

    linkset = payload.get("linkset")
    if not isinstance(linkset, list):
        raise CatalogError("API Catalogue must contain a 'linkset' array")

    services: list[CatalogService] = []
    for index, entry in enumerate(linkset):
        location = f"linkset entry {index}"
        if not isinstance(entry, dict):
            raise CatalogError(f"{location} must be an object")

        anchor = entry.get("anchor")
        if not isinstance(anchor, str) or not anchor:
            raise CatalogError(f"{location} must contain a non-empty 'anchor'")

        describedby = entry.get("describedby")
        if not isinstance(describedby, list):
            raise CatalogError(f"{location} must contain a 'describedby' array")

        links: list[CatalogLink] = []
        for link_index, link in enumerate(describedby):
            link_location = f"{location} describedby link {link_index}"
            if not isinstance(link, dict):
                raise CatalogError(f"{link_location} must be an object")

            href = link.get("href")
            if not isinstance(href, str) or not href:
                raise CatalogError(
                    f"{link_location} must contain a non-empty 'href'"
                )

            title_value = link.get("title")
            if "title" in link and not isinstance(title_value, str):
                raise CatalogError(f"{link_location} 'title' must be a string")

            title = title_value if isinstance(title_value, str) else None
            links.append(CatalogLink(href=href, title=title))

        services.append(CatalogService(anchor=anchor, describedby=tuple(links)))

    return services
