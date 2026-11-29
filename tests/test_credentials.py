from __future__ import annotations

import os
from unittest.mock import patch

import pytest

from circuitgen.credentials import resolve_api_key


def test_explicit_key_takes_precedence_without_changing_environment():
    with patch.dict(os.environ, {"GEMINI_API_KEY": "environment-key"}):
        assert resolve_api_key("GEMINI_API_KEY", "direct-key") == ("direct-key", "argument")
        assert os.environ["GEMINI_API_KEY"] == "environment-key"


def test_environment_key_is_available_to_library():
    with patch.dict(os.environ, {"GEMINI_API_KEY": "environment-key"}):
        assert resolve_api_key("GEMINI_API_KEY") == ("environment-key", "environment")


def test_library_does_not_read_cli_saved_keys():
    with patch.dict(os.environ, {}, clear=True):
        with patch("keyring.get_password") as stored:
            assert resolve_api_key("GEMINI_API_KEY") == (None, "none")
            stored.assert_not_called()


def test_empty_key_falls_back_and_invalid_type_is_rejected():
    with patch.dict(os.environ, {"GEMINI_API_KEY": "environment-key"}):
        assert resolve_api_key("GEMINI_API_KEY", "  ") == (
            "environment-key", "environment")
        with pytest.raises(TypeError, match="api_key must be a string or None"):
            resolve_api_key("GEMINI_API_KEY", 123)
