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
