"""Exercise stderr emission through the actual bridge entry point, offline."""

import json
import sys
from unittest.mock import AsyncMock

import pytest

import python_bridge as bridge
from lib.acquisition import AcquisitionError
from lib.sources.errors import (
    AllSourcesFailedError,
    SourceConfigurationError,
    SourceError,
)


async def emit_failure(error, monkeypatch, capsys):
    monkeypatch.setattr(bridge, "_session_input", None)
    monkeypatch.setattr(bridge, "_eapi_client", None)
    monkeypatch.setattr(bridge, "_source_router", None)
    monkeypatch.setenv("ZLIBRARY_EMAIL", "reader@example.test")
    monkeypatch.setenv("ZLIBRARY_PASSWORD", "fake-password-marker")
    monkeypatch.setattr(
        bridge, "_dispatch_bridge_function", AsyncMock(side_effect=error)
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "python_bridge.py",
            "search_multi_source",
            '{"query":"book","source":"libgen"}',
        ],
    )
    with pytest.raises(SystemExit) as stopped:
        await bridge.main()
    assert stopped.value.code == 1
    streams = capsys.readouterr()
    assert streams.out == ""
    return streams.err.strip().splitlines()[-1]


LONG_TEXT = 'Provider title é 🌍 \\ " fake-password-marker ' * 100
MIRRORS = [
    {"provider": "libgen", "host": "li.example.test", "reason": "dns_failure"},
    {"provider": "libgen", "host": "vg.example.test", "reason": "read_timeout"},
    {"provider": "libgen", "host": "la.example.test", "reason": "protocol_error"},
]


def bounded(line):
    assert len(line.encode("utf-8")) <= 2048
    return json.loads(line)


async def test_long_aggregate(monkeypatch, capsys):
    error = AllSourcesFailedError(
        "search", [SourceError(**item, detail=LONG_TEXT) for item in MIRRORS]
    )
    line = await emit_failure(error, monkeypatch, capsys)
    assert bounded(line)["details"] == {"operation": "search", "failures": MIRRORS}
    assert "Provider title" not in line
    assert "fake-password-marker" not in line


@pytest.mark.parametrize("integrity", [True, False])
async def test_overfull_aggregate(integrity, monkeypatch, capsys):
    children = [
        {
            "provider": "libgen",
            "host": f"mirror-{i}.example.test",
            "reason": "integrity_mismatch"
            if integrity and i in (30, 35)
            else "protocol_error"
            if i == 39
            else "dns_failure",
        }
        for i in range(40)
    ]
    error = AllSourcesFailedError("search", [SourceError(**item) for item in children])
    line = await emit_failure(error, monkeypatch, capsys)
    details = bounded(line)["details"]
    failures = details["failures"]
    assert details["omitted_failures"] > 0
    assert len(failures) + details["omitted_failures"] == len(children)
    required = [children[30], children[-1]] if integrity else [children[-1]]
    prefix = [c for c in children if c not in required][: len(failures) - len(required)]
    assert failures == [c for c in children if c in prefix + required]


async def test_short_envelope_bytes(monkeypatch, capsys):
    error = SourceError(**MIRRORS[0], detail="fake-password-marker")
    line = await emit_failure(error, monkeypatch, capsys)
    message = (
        "libgen (li.example.test) could not be resolved (DNS returned no address)"
        " [<redacted>]"
    )
    assert line == json.dumps(
        {
            "error": message,
            "type": "SourceError",
            "details": {
                **MIRRORS[0],
                "detail": "<redacted>",
                "message": message,
                "operation": "search",
            },
        }
    )


@pytest.mark.parametrize(
    "error,details",
    [
        (
            SourceError(**MIRRORS[0], detail=LONG_TEXT),
            {**MIRRORS[0], "operation": "search"},
        ),
        (
            AcquisitionError("output_refused", LONG_TEXT, occupied=True),
            {
                "reason": "output_refused",
                "request_issued": False,
                "destination_occupied": True,
                "operation": "search",
            },
        ),
        (
            SourceConfigurationError(LONG_TEXT, variable="PYTHON_BRIDGE_TIMEOUT"),
            {
                "reason": "configuration_error",
                "request_issued": False,
                "variable": "PYTHON_BRIDGE_TIMEOUT",
                "operation": "search",
            },
        ),
        (ValueError(LONG_TEXT), None),
    ],
)
async def test_long_other_exceptions(error, details, monkeypatch, capsys):
    line = await emit_failure(error, monkeypatch, capsys)
    parsed = bounded(line)
    assert parsed["type"] == type(error).__name__
    assert parsed.get("details") == details
    assert "Provider title" not in line
    assert "fake-password-marker" not in line


def encode_details(details, kind="AllSourcesFailedError"):
    return bridge._encode_bridge_failure(
        {"error": LONG_TEXT, "type": kind, "details": details}
    )


@pytest.mark.parametrize("size", [2048, 2049])
def test_original_byte_boundary(size):
    info = {"error": "x" * (size - 35), "type": "ValueError"}
    original = json.dumps(info)
    info["error"] += "x" * (size - len(original))
    original = json.dumps(info)
    assert len(original.encode("utf-8")) == size
    encoded = bridge._encode_bridge_failure(info)
    if size == 2048:
        assert encoded == original
    else:
        assert bounded(encoded)["type"] == "ValueError"
        assert encoded != original


@pytest.mark.parametrize("kind", ["single", "aggregate"])
@pytest.mark.parametrize(
    "host", ["x" * 3000, "user@example.test/path"], ids=["overlong", "not-hostname"]
)
async def test_invalid_host(kind, host, monkeypatch, capsys):
    child = SourceError("libgen", host, LONG_TEXT, reason="http_error")
    error = child if kind == "single" else AllSourcesFailedError("search", [child])
    line = await emit_failure(error, monkeypatch, capsys)
    details = bounded(line)["details"]
    actual = details if kind == "single" else details["failures"][0]
    assert actual["host"] == "<invalid>"
    assert actual["reason"] == "http_error"
    assert host not in line


@pytest.mark.parametrize("aggregate", [True, False])
def test_closed_http_detail_survives(aggregate):
    children = [
        {"provider": "libgen", "reason": "http_error", "detail": "HTTP 503"},
        {"provider": "libgen", "reason": "http_error", "detail": "HTTP 404"},
        {"provider": "libgen", "reason": "http_error", "detail": "HTTP 503 extra"},
        {"provider": "libgen", "reason": "protocol_error", "detail": "HTTP 503"},
    ]
    details = {"failures": children} if aggregate else children[0]
    result = bounded(encode_details(details))["details"]
    if aggregate:
        assert result["failures"] == [
            *children[:2],
            {"provider": "libgen", "reason": "http_error"},
            {"provider": "libgen", "reason": "protocol_error"},
        ]
    else:
        assert result == children[0]


@pytest.mark.parametrize(
    "reason,detail",
    [
        ("http_error", "HTTP 408"),
        ("http_error", "HTTP 429"),
        ("http_error", "HTTP 599"),
        ("read_timeout", "free text"),
    ],
)
def test_required_transient_witness(reason, detail):
    children = [
        {"provider": "libgen", "host": f"mirror-{i}.test", "reason": "protocol_error"}
        for i in range(40)
    ]
    children[37] = {**children[37], "reason": reason, "detail": detail}
    result = bounded(encode_details({"failures": children}))["details"]
    expected = {**children[37]}
    if reason != "http_error":
        del expected["detail"]
    assert expected in result["failures"]
    assert result["failures"][-1] == children[-1]


def hostname(index, size):
    remaining = size - len(str(index)) - 6
    labels = []
    while remaining > 60:
        labels.append("a" * 60)
        remaining -= 61
    labels.append("a" * remaining)
    return ".".join([str(index), *labels, "test"])


def test_fill_skips_large_candidate_and_keeps_exact_fit_in_order():
    children = [
        {"provider": "libgen", "host": hostname(i, 253), "reason": "protocol_error"}
        for i in range(40)
    ]
    children[30] = {
        "provider": "libgen",
        "host": "integrity.test",
        "reason": "integrity_mismatch",
    }
    children[39] = {
        "provider": "libgen",
        "host": "last.test",
        "reason": "protocol_error",
    }
    # Five full hosts fit; the sixth does not. The next has 199 bytes of room,
    # including the 58-byte JSON child overhead and separator.
    children[6]["host"] = hostname(6, 141)
    encoded = encode_details({"operation": "search", "failures": children})
    result = bounded(encoded)["details"]
    assert len(encoded.encode("utf-8")) == 2048
    assert result["failures"] == [children[i] for i in (0, 1, 2, 3, 4, 6, 30, 39)]
    assert result["omitted_failures"] == 32


def test_mandatory_values_that_do_not_fit():
    children = [
        {"provider": "libgen", "reason": "integrity_mismatch", "host": "x" * 3000},
        {"provider": "libgen", "reason": "protocol_error", "host": "x" * 3000},
    ]
    # Removing hosts alone cannot repair this envelope.
    result = bounded(encode_details({"operation": "x" * 3000, "failures": children}))
    assert result["type"] == "AllSourcesFailedError"
    assert [f["reason"] for f in result["details"]["failures"]] == [
        "integrity_mismatch",
        "protocol_error",
    ]


def test_oversized_single_structured_values():
    result = bounded(
        encode_details(
            {
                "reason": "output_refused",
                "request_issued": False,
                "destination_occupied": True,
                "operation": "x" * 3000,
            },
            "AcquisitionError",
        )
    )
    assert result["type"] == "AcquisitionError"
    assert result["details"]["reason"] == "output_refused"
    assert result["details"]["request_issued"] is False
    assert result["details"]["destination_occupied"] is True


def test_oversized_type_without_details():
    result = bounded(
        bridge._encode_bridge_failure({"error": LONG_TEXT, "type": "x" * 3000})
    )
    assert isinstance(result["type"], str)
    assert isinstance(result["error"], str)


@pytest.mark.parametrize("reason", ["quota_exhausted", "protocol_error"])
def test_required_nonconfiguration_witness(reason):
    children = [
        {
            "provider": "libgen",
            "host": f"mirror-{i}.test",
            "reason": "configuration_error",
        }
        for i in range(40)
    ]
    children[37]["reason"] = reason
    result = bounded(encode_details({"failures": children}))["details"]
    assert children[37] in result["failures"]


def test_first_integrity_is_kept_even_if_last_is_integrity():
    failures = [
        {"provider": "libgen", "host": f"mirror-{i}.test", "reason": "protocol_error"}
        for i in range(40)
    ]
    failures[35].update(reason="integrity_mismatch", request_issued=False)
    failures[39].update(reason="integrity_mismatch", request_issued=True)
    result = bounded(encode_details({"failures": failures}))["details"]
    assert failures[35] in result["failures"]
    assert result["failures"][-1] == failures[39]


def test_fallback_preserves_http_and_issuance_evidence():
    children = [
        {"provider": "libgen", "reason": "http_error", "detail": "HTTP 503"},
        {
            "provider": "libgen",
            "reason": "output_refused",
            "request_issued": False,
            "destination_occupied": True,
        },
    ]
    result = bounded(encode_details({"operation": "x" * 3000, "failures": children}))
    assert result["details"]["failures"] == children
    assert result["details"]["omitted_failures"] == 0


def test_nonpermanent_witness_is_not_displaced_by_quota_failure():
    children = [
        {
            "provider": "libgen",
            "host": f"mirror-{i}.test",
            "reason": "configuration_error",
        }
        for i in range(40)
    ]
    children[35]["reason"] = "quota_exhausted"
    children[37]["reason"] = "protocol_error"
    result = bounded(encode_details({"failures": children}))["details"]
    assert children[37] in result["failures"]


def test_fallback_retains_classification_when_mandatory_child_has_huge_field():
    children = [
        {"provider": "libgen", "reason": "http_error", "detail": "HTTP 503"},
        {
            "provider": "libgen",
            "reason": "protocol_error",
            "unexpected": "x" * 3000,
        },
    ]
    result = bounded(encode_details({"failures": children}))
    assert result["details"]["failures"] == [
        children[0],
        {"provider": "libgen", "reason": "protocol_error"},
    ]


def test_fallback_replaces_unbounded_type_without_discarding_details():
    result = bounded(encode_details({"reason": "dns_failure"}, "x" * 3000))
    assert result["type"] == "BridgeError"
    assert result["details"]["reason"] == "dns_failure"


@pytest.mark.parametrize(
    "decoy",
    [
        {"reason": "http_error", "detail": "HTTP 404"},
        {"reason": "http_error", "detail": "HTTP 503 extra"},
        {"reason": "http_error", "detail": "HTTP 503", "status_code": 404},
        {"reason": "tls_error"},
    ],
)
def test_nontransient_decoy_cannot_displace_real_witness(decoy):
    children = [
        {"provider": "libgen", "host": f"mirror-{i}.test", "reason": "protocol_error"}
        for i in range(40)
    ]
    children[36].update(decoy)
    children[37].update(reason="http_error", detail="HTTP 503")
    result = bounded(encode_details({"failures": children}))["details"]
    assert children[37] in result["failures"]


def test_fallback_keeps_unrecognized_top_level_reason_as_unknown():
    # A present string reason overrides everyFailureHasReason's child walk,
    # even if the reason is not recognized. Do not turn it into all-config.
    children = [{"provider": "libgen", "reason": "configuration_error"}]
    result = bounded(encode_details({"reason": "x" * 3000, "failures": children}))
    assert result["details"]["reason"] == "unknown"
    assert result["details"]["failures"] == children


@pytest.mark.parametrize("size", [253, 254])
def test_compacted_hostname_boundary(size):
    host = hostname(0, size)
    assert len(host.encode("ascii")) == size
    result = bounded(
        encode_details({"reason": "dns_failure", "host": host}, "SourceError")
    )
    assert result["details"]["host"] == (host if size == 253 else "<invalid>")
