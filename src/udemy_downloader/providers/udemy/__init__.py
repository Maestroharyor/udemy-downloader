"""Udemy provider adapter."""

from udemy_downloader.providers.udemy.adapter import UdemyAdapter
from udemy_downloader.providers.udemy.capabilities import UDEMY_CAPABILITIES
from udemy_downloader.providers.udemy.endpoints import (
    EndpointDef,
    EndpointRegistry,
    load_registry,
)

__all__ = [
    "UDEMY_CAPABILITIES",
    "EndpointDef",
    "EndpointRegistry",
    "UdemyAdapter",
    "load_registry",
]
