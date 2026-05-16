"""ProviderAdapter contract (spec §16.1).

The only thing services know about providers. Adapters return DTOs; the rest
of the app speaks DTO. The capability matrix is published statically per §16.4
so the UI can hide actions and the engine can refuse operations.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Mapping
from typing import ClassVar

from udemy_downloader.dtos import (
    AccountInfoDTO,
    CourseStructureDTO,
    CourseSummaryDTO,
    LectureDetailDTO,
    SessionDTO,
    SessionValidation,
)


class ProviderAdapter(ABC):
    name: ClassVar[str]
    adapter_version: ClassVar[str]
    capabilities: ClassVar[Mapping[str, bool | str]]

    @abstractmethod
    async def validate_session(self, session: SessionDTO) -> SessionValidation: ...

    @abstractmethod
    async def account_info(self, session: SessionDTO) -> AccountInfoDTO: ...

    @abstractmethod
    def list_catalog(self, session: SessionDTO) -> AsyncIterator[CourseSummaryDTO]:
        """Async-iterating because Udemy merges two paginated endpoints."""
        ...

    @abstractmethod
    async def fetch_structure(
        self, session: SessionDTO, course_id: str
    ) -> CourseStructureDTO: ...

    @abstractmethod
    async def fetch_lecture_detail(
        self, session: SessionDTO, course_id: str, lecture_id: str
    ) -> LectureDetailDTO: ...
