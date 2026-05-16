"""UdemyAdapter — read-only catalog + structure + lecture detail.

list_catalog merges two paginated endpoints (subscribed-courses + subscription-
course-enrollments) and dedupes by provider_course_id. This is the structural
answer to "buy + enroll both work" from the original brief.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Mapping
from typing import ClassVar

import httpx

from udemy_downloader.dtos import (
    AccountInfoDTO,
    CourseStructureDTO,
    CourseSummaryDTO,
    LectureDetailDTO,
    SessionDTO,
    SessionValidation,
)
from udemy_downloader.providers.base import ProviderAdapter
from udemy_downloader.providers.udemy.auth import headers_for
from udemy_downloader.providers.udemy.capabilities import UDEMY_CAPABILITIES
from udemy_downloader.providers.udemy.endpoints import EndpointRegistry
from udemy_downloader.providers.udemy.parsers import (
    parse_curriculum_items_page,
    parse_lecture_detail,
    parse_subscribed_courses_page,
    parse_subscription_enrollments_page,
)

log = logging.getLogger(__name__)


class UdemyAdapter(ProviderAdapter):
    name: ClassVar[str] = "udemy"
    adapter_version: ClassVar[str] = "1.0.0"
    capabilities: ClassVar[Mapping[str, bool | str]] = UDEMY_CAPABILITIES

    def __init__(
        self,
        client: httpx.AsyncClient,
        registry: EndpointRegistry,
    ) -> None:
        self._client = client
        self._registry = registry

    # ------------------------------------------------------------------
    # Session
    # ------------------------------------------------------------------

    async def validate_session(self, session: SessionDTO) -> SessionValidation:
        endpoint = self._registry.get("catalog_subscribed")
        try:
            response = await self._client.get(
                endpoint.url(),
                headers=headers_for(session),
                params={**endpoint.query_params, "page_size": "1"},
            )
        except httpx.HTTPError as exc:
            return SessionValidation(ok=False, reason=f"network: {exc}")
        if response.status_code in (401, 403):
            return SessionValidation(ok=False, reason=f"unauthorized: {response.status_code}")
        if response.status_code >= 400:
            return SessionValidation(ok=False, reason=f"http {response.status_code}")
        # The catalog endpoint doesn't return an account email directly.
        # If/when needed, account_info() does a separate call.
        return SessionValidation(ok=True, account_email=None)

    async def account_info(self, session: SessionDTO) -> AccountInfoDTO:
        # MVP doesn't surface a friendly display name; the email isn't returned
        # by the catalog endpoint either. Use whatever is already on the
        # in-memory SessionDTO.
        return AccountInfoDTO(
            account_email=session.account_email or "",
            display_name=None,
        )

    # ------------------------------------------------------------------
    # Catalog
    # ------------------------------------------------------------------

    async def authenticated_get(
        self, session: SessionDTO, url: str
    ) -> httpx.Response:
        """Fetch `url` with the user's bearer token applied. Plan M2.10.5:
        used by the engine layer (which cannot import providers.udemy.auth
        directly per spec §5) to fetch AES-128 key URLs.
        """
        return await self._get(url, session)

    async def list_catalog(
        self, session: SessionDTO
    ) -> AsyncIterator[CourseSummaryDTO]:
        seen: set[str] = set()
        async for summary in self._iter_subscribed(session):
            if summary.provider_course_id in seen:
                continue
            seen.add(summary.provider_course_id)
            yield summary
        async for summary in self._iter_subscription(session):
            if summary.provider_course_id in seen:
                continue
            seen.add(summary.provider_course_id)
            yield summary

    async def _iter_subscribed(
        self, session: SessionDTO
    ) -> AsyncIterator[CourseSummaryDTO]:
        endpoint = self._registry.get("catalog_subscribed")
        url: str | None = endpoint.url()
        params: dict[str, str] | None = endpoint.query_params
        while url:
            response = await self._get(url, session, params=params)
            data = response.json()
            for summary in parse_subscribed_courses_page(data):
                yield summary
            url = data.get("next")
            params = None  # `next` URL already has them

    async def _iter_subscription(
        self, session: SessionDTO
    ) -> AsyncIterator[CourseSummaryDTO]:
        endpoint = self._registry.get("catalog_subscription_enrollments")
        url: str | None = endpoint.url()
        params: dict[str, str] | None = endpoint.query_params
        while url:
            try:
                response = await self._get(url, session, params=params)
            except httpx.HTTPStatusError as exc:
                # Subscription endpoint may 403 for users with no Personal Plan;
                # treat that as "no subscription rows" rather than a hard error.
                if exc.response.status_code in (403, 404):
                    return
                raise
            data = response.json()
            for summary in parse_subscription_enrollments_page(data):
                yield summary
            url = data.get("next")
            params = None

    # ------------------------------------------------------------------
    # Structure + Lecture detail
    # ------------------------------------------------------------------

    async def fetch_structure(
        self, session: SessionDTO, course_id: str
    ) -> CourseStructureDTO:
        endpoint = self._registry.get("course_structure")
        try:
            response = await self._get(
                endpoint.url(course_id=course_id), session, params=endpoint.query_params
            )
            data = response.json()
            return parse_curriculum_items_page(data, provider_course_id=course_id)
        except httpx.HTTPStatusError as exc:
            if not endpoint.fallbacks:
                raise
            # Try the first fallback.
            log.warning(
                "primary endpoint %s failed (%s); trying fallback %s",
                endpoint.name,
                exc.response.status_code,
                endpoint.fallbacks[0],
            )
            fallback = self._registry.get(endpoint.fallbacks[0])
            response = await self._get(
                fallback.url(course_id=course_id), session, params=fallback.query_params
            )
            data = response.json()
            return parse_curriculum_items_page(data, provider_course_id=course_id)

    async def fetch_lecture_detail(
        self, session: SessionDTO, course_id: str, lecture_id: str
    ) -> LectureDetailDTO:
        endpoint = self._registry.get("lecture_detail")
        response = await self._get(
            endpoint.url(course_id=course_id, lecture_id=lecture_id),
            session,
            params=endpoint.query_params,
        )
        return parse_lecture_detail(response.json())

    # ------------------------------------------------------------------
    # HTTP helper
    # ------------------------------------------------------------------

    async def _get(
        self,
        url: str,
        session: SessionDTO,
        *,
        params: dict[str, str] | None = None,
    ) -> httpx.Response:
        response = await self._client.get(
            url,
            headers=headers_for(session),
            params=params,
        )
        response.raise_for_status()
        return response
