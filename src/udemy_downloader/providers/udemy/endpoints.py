"""Endpoint registry loader.

Loads `endpoint_registry.json`, exposes `get_endpoint(name)` returning an
EndpointDef with a substituted URL given path params. Health tracking lives
in the `endpoint_registry_state` repo, updated by the adapter on success/fail.

The bundled default ships with the package; on first launch the app copies
it to `${STORAGE_ROOT}/.app/endpoint_registry.json` (handled by the
session/registry service in M1.9). For now the loader can read either path.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from string import Formatter


@dataclass(frozen=True)
class EndpointDef:
    name: str
    url_template: str
    method: str
    query_params: dict[str, str]
    response_parser: str
    fallbacks: tuple[str, ...]

    def url(self, **path_params: str) -> str:
        # Validate path params match template placeholders.
        placeholders = {
            field_name
            for _, field_name, _, _ in Formatter().parse(self.url_template)
            if field_name
        }
        missing = placeholders - set(path_params)
        if missing:
            raise KeyError(f"missing path params for {self.name}: {missing}")
        return self.url_template.format(**path_params)


@dataclass(frozen=True)
class EndpointRegistry:
    provider: str
    adapter_version: str
    endpoints: dict[str, EndpointDef]

    def get(self, name: str) -> EndpointDef:
        if name not in self.endpoints:
            raise KeyError(f"unknown endpoint: {name}")
        return self.endpoints[name]


def load_registry(path: Path, *, provider: str = "udemy") -> EndpointRegistry:
    raw = json.loads(path.read_text())
    if provider not in raw:
        raise KeyError(f"provider {provider!r} not in registry {path}")
    block = raw[provider]
    endpoints: dict[str, EndpointDef] = {}
    for name, e in block.get("endpoints", {}).items():
        endpoints[name] = EndpointDef(
            name=name,
            url_template=e["url_template"],
            method=str(e.get("method", "GET")).upper(),
            query_params=dict(e.get("query_params", {})),
            response_parser=str(e.get("response_parser", "v1")),
            fallbacks=tuple(e.get("fallbacks", [])),
        )
    return EndpointRegistry(
        provider=provider,
        adapter_version=str(block.get("adapter_version", "0.0.0")),
        endpoints=endpoints,
    )
