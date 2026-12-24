"""Canonical JSON without float: sorted keys, Unicode NFC, compact separators, UTF-8."""

from __future__ import annotations

import hashlib
import json
import unicodedata
from collections.abc import Mapping
from typing import Any


class CanonicalError(ValueError):
    """Raised when a value cannot be serialized canonically."""


def _normalize(value: Any, path: str) -> Any:
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        raise CanonicalError(f"float is not allowed at {path or '$'}")
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise CanonicalError(f"non-string key at {path or '$'}")
            norm_key = unicodedata.normalize("NFC", key)
            if norm_key in out:
                raise CanonicalError(f"duplicate key after NFC at {path or '$'}")
            out[norm_key] = _normalize(item, f"{path}.{norm_key}")
        return out
    if isinstance(value, list | tuple):
        return [_normalize(item, f"{path}[{i}]") for i, item in enumerate(value)]
    raise CanonicalError(f"unsupported type {type(value).__name__} at {path or '$'}")


def canonical_json(value: Any) -> bytes:
    """Return the canonical UTF-8 JSON bytes of a value."""
    normalized = _normalize(value, "")
    text = json.dumps(
        normalized, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return text.encode("utf-8")


def sha256_hex(value: Any) -> str:
    """Return the SHA-256 hex digest of the canonical JSON of a value."""
    return hashlib.sha256(canonical_json(value)).hexdigest()
