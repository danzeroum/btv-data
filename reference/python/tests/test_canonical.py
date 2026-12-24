from __future__ import annotations

import hashlib

import pytest

from btv_data.canonical import CanonicalError, canonical_json, sha256_hex


def test_keys_are_sorted_recursively_with_compact_separators():
    value = {"b": 1, "a": {"d": [3, {"z": None, "y": True}], "c": "x"}}
    assert canonical_json(value) == b'{"a":{"c":"x","d":[3,{"y":true,"z":null}]},"b":1}'


def test_unicode_is_normalized_to_nfc_in_values_and_keys():
    decomposed = "e\u0301"
    composed = "\u00e9"
    assert canonical_json({decomposed: decomposed}) == canonical_json({composed: composed})
    assert canonical_json(composed) == f'"{composed}"'.encode()


def test_output_is_utf_8_without_ascii_escaping():
    assert canonical_json("\u00e9") == b'"\xc3\xa9"'


@pytest.mark.parametrize("value", [1.0, 0.5, float("nan"), float("inf"), float("-inf")])
def test_float_is_rejected(value):
    with pytest.raises(CanonicalError):
        canonical_json(value)


def test_float_is_rejected_when_nested():
    with pytest.raises(CanonicalError):
        canonical_json({"a": [1, {"b": 2.0}]})


def test_bool_is_not_int():
    assert canonical_json({"a": True}) == b'{"a":true}'
    assert canonical_json({"a": 1}) == b'{"a":1}'
    assert sha256_hex({"a": True}) != sha256_hex({"a": 1})


def test_non_string_keys_and_unsupported_types_are_rejected():
    with pytest.raises(CanonicalError):
        canonical_json({1: "a"})
    with pytest.raises(CanonicalError):
        canonical_json({"a": {1, 2}})
    with pytest.raises(CanonicalError):
        canonical_json({"a": b"raw"})


def test_duplicate_keys_after_normalization_are_rejected():
    with pytest.raises(CanonicalError):
        canonical_json({"e\u0301": 1, "\u00e9": 2})


def test_sha256_matches_hashlib_over_canonical_bytes():
    value = {"b": [1, 2], "a": "x"}
    assert sha256_hex(value) == hashlib.sha256(canonical_json(value)).hexdigest()
    assert len(sha256_hex({})) == 64
    assert sha256_hex({}) == hashlib.sha256(b"{}").hexdigest()


def test_tuples_and_lists_are_equivalent():
    assert canonical_json({"a": (1, 2)}) == canonical_json({"a": [1, 2]})
