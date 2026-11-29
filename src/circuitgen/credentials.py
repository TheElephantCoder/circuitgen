"""Resolve API keys supplied to the Python library."""
from __future__ import annotations

import os


def resolve_api_key(env_var: str, api_key: str | None = None) -> tuple[str | None, str]:
    if api_key is not None:
        if not isinstance(api_key, str):
            raise TypeError("api_key must be a string or None")
        if api_key.strip():
            return api_key.strip(), "argument"

    environment_key = os.environ.get(env_var, "").strip()
    if environment_key:
        return environment_key, "environment"

    return None, "none"
