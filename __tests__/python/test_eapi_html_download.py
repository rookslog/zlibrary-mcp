"""Reject HTML at the real EAPI transfer boundary, before acquisition publication."""

import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from lib import acquisition, python_bridge as bridge
from lib.sources.errors import ProviderResponseError
from zlibrary.eapi import EAPIClient

BOOK = {
    "source": "zlibrary",
    "id": "123",
    "hash": "offline-hash",
    "title": "Chosen",
    "extension": "pdf",
}


def minimal_pdf():
    """A small one-page PDF with a real cross-reference table."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 72 72] /Resources << >> >>",
    ]
    body = bytearray(b"%PDF-1.7\n")
    offsets = []
    for index, obj in enumerate(objects, 1):
        offsets.append(len(body))
        body.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(body)
    body.extend(b"xref\n0 4\n0000000000 65535 f \n")
    for offset in offsets:
        body.extend(f"{offset:010} 00000 n \n".encode())
    body.extend(
        f"trailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(body)


PDF = minimal_pdf()
HTML = b"<html><title>offline-page-title-marker</title>denied</html>"
URL = "https://download.example.test/book.pdf?token=offline-query-marker"


class Chunks(httpx.AsyncByteStream):
    def __init__(self, chunks):
        self.chunks = chunks

    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk


@pytest.fixture
def offline_download(monkeypatch):
    """Install a real client with only link lookup and HTTP transport replaced."""
    client = EAPIClient("api.example.test", "offline-id", "offline-key")
    client.get_download_link = AsyncMock(return_value={"downloadLink": URL})
    monkeypatch.setattr(bridge, "_eapi_client", client)
    client_type = httpx.AsyncClient
    requests = []

    def serve(chunks, content_type):
        def handler(request):
            requests.append(request)
            return httpx.Response(
                200,
                headers={"content-type": content_type},
                stream=Chunks(chunks),
            )

        def offline_client(**kwargs):
            return client_type(transport=httpx.MockTransport(handler), **kwargs)

        monkeypatch.setattr(httpx, "AsyncClient", offline_client)

    return client, requests, serve


async def acquire(tmp_path, book=BOOK, filename="chosen.pdf", **kwargs):
    return await acquisition.acquire(
        book, str(tmp_path), filename=filename, transfer=bridge.download_book, **kwargs
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "chunks",
    [
        [HTML],
        [b"<!DOCTYPE HTML>\n" + HTML],
        [b"\xef", b"\xbb\xbf \t\r\n<HT", b"ML>" + HTML],
        [HTML[:3], HTML[3:] + b"x" * 65536, b"</body></html>"],
        [b"<head>" + HTML],
        [b"<body>" + HTML],
        [b"<script>" + HTML],
        [b'<html lang="en">' + HTML],
        [b"<head\n>" + HTML],
        [b'<body class="x">' + HTML],
        [b'<script src="x">' + HTML],
        [b"<!-- comment -->" + HTML],
        [b" " * 4000, HTML],
        [b" " * 4090, HTML],  # The closing > of <html> is byte 4096.
        [b"<!-- comment -->plain text"],
        [b"<!-- comment --> <Other/>"],
        [b"<!-- comment --> <FictionBookish>"],
        [b"<!-- comment --> <FictionBook/>"],
        [b"<!-- comment --> <fictionbook>"],
        [b"<!-- comment -->plain text <FictionBook>"],
        [b"<!-- first --> <!-- second -->" + HTML],
        [b"<!-- unclosed <FictionBook>"],
        [b"<!--><FictionBook>"],
        [b"<!---><FictionBook>"],
        [b"<!--" + b" " * 4092 + b"--><FictionBook>"],
    ],
    ids=[
        "bare",
        "doctype",
        "split-bom",
        "multi-chunk",
        "head",
        "body",
        "script",
        "html-attribute",
        "head-newline",
        "body-attribute",
        "script-attribute",
        "comment",
        "late-html",
        "html-ends-at-window",
        "comment-text",
        "comment-other-element",
        "comment-root-prefix",
        "comment-root-slash",
        "comment-lowercase-root",
        "comment-text-before-root",
        "two-comments-html",
        "unclosed-comment",
        "overlapping-comment-close-two-hyphens",
        "overlapping-comment-close-one-hyphen",
        "comment-closes-outside-window",
    ],
)
@pytest.mark.parametrize(
    "content_type", ["text/html", "application/pdf", "application/octet-stream"]
)
async def test_html_cannot_complete_or_be_reused(
    tmp_path, offline_download, caplog, capsys, chunks, content_type
):
    client, requests, serve = offline_download
    serve(chunks, content_type)

    with pytest.raises(ProviderResponseError) as caught:
        await acquire(tmp_path)

    assert caught.value.provider == "zlibrary"
    assert caught.value.host == "download.example.test"
    assert caught.value.reason == "protocol_error"
    assert caught.value.detail == "Download returned an HTML body"
    assert not (tmp_path / "chosen.pdf").exists()
    receipt = tmp_path / "chosen.pdf.acq.json"
    record = json.loads(receipt.read_text())
    assert list(tmp_path.glob("*.acq.json")) == [receipt]
    assert record["state"] == "intent"
    assert record["sha256"] is None
    assert record["bytes"] is None
    assert not any(p.name.startswith(".eapi-") for p in tmp_path.iterdir())
    assert all(
        b"offline-page-title-marker" not in p.read_bytes()
        for p in tmp_path.rglob("*")
        if p.is_file()
    )
    assert await acquire(tmp_path, receipt_only=True) == {"receipt_hit": False}
    client.get_download_link.assert_awaited_once_with(123, "offline-hash")
    assert len(requests) == 1
    captured = capsys.readouterr()
    diagnostics = (
        str(caught.value)
        + json.dumps(caught.value.to_dict())
        + caplog.text
        + captured.out
        + captured.err
    )
    assert "offline-page-title-marker" not in diagnostics
    assert "offline-query-marker" not in diagnostics
    assert HTML.decode() not in diagnostics


@pytest.mark.asyncio
@pytest.mark.parametrize("content_type", ["application/pdf", "text/html"])
async def test_pdf_succeeds_and_reuses_receipt(
    tmp_path, offline_download, content_type
):
    client, requests, serve = offline_download
    serve([PDF[:3], PDF[3:]], content_type)

    first = await acquire(tmp_path)
    receipt = Path(first["record"])
    original = receipt.read_bytes()
    assert first["verified"] == "sha256"
    assert first["bytes"] == len(PDF)
    assert first["transfer_skipped"] is False
    assert Path(first["path"]).read_bytes() == PDF
    record = json.loads(original)
    assert record["state"] == "complete"
    assert record["sha256"] == hashlib.sha256(PDF).hexdigest()

    second = await acquire(tmp_path)
    assert second["transfer_skipped"] is True
    assert second["path"] == first["path"]
    assert receipt.read_bytes() == original
    client.get_download_link.assert_awaited_once_with(123, "offline-hash")
    assert len(requests) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "extension,body",
    [
        ("fb2", b'<?xml version="1.0"?><FictionBook><body/></FictionBook>'),
        (
            "fb2",
            b"<!-- made by a converter -->\n"
            b'<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0">'
            b"<body/></FictionBook>",
        ),
        (
            "fb2",
            b"<!-- first --> \n<!-- second -->\t<FictionBook><body/></FictionBook>",
        ),
        ("fb2", b"<!----><FictionBook><body/></FictionBook>"),
        ("txt", b"<htmlish quoted example"),
        ("txt", b"<header>Literal text example"),
        ("txt", b"<bodyguard quoted example"),
        ("txt", b"<scripted quoted example"),
        ("rtf", b"{\\rtf1 synthetic text}"),
        ("txt", b"Plain text mentions <html> later."),
        # The closing > of <html> is byte 4097, just outside the window.
        pytest.param(
            "txt",
            b" " * 4091 + b"<html> is a literal example in this text document.",
            id="html-ends-just-outside-window",
        ),
        ("txt", b" " * 4096 + b"<html> is a literal example in this text document."),
        ("djvu", b"AT&TFORM\x00\x00\x00\x10DJVU"),
        ("mobi", b"\x00" * 60 + b"BOOKMOBI"),
        ("azw3", b"\x00" * 60 + b"BOOKMOBI"),
        ("epub", b"PK\x03\x04" + b"application/epub+zip"),
    ],
)
async def test_non_html_formats_are_not_rejected(
    tmp_path, offline_download, extension, body
):
    _, requests, serve = offline_download
    serve([body], "application/octet-stream")
    result = await acquire(
        tmp_path, {**BOOK, "extension": extension}, f"chosen.{extension}"
    )
    assert Path(result["path"]).read_bytes() == body
    assert result["verified"] == "sha256"
    assert len(requests) == 1


@pytest.mark.asyncio
async def test_refusal_preserves_existing_file_and_receipt(tmp_path, offline_download):
    client, requests, serve = offline_download
    serve([PDF], "application/pdf")
    first = await acquire(tmp_path)
    target = Path(first["path"])
    receipt = Path(first["record"])
    original = receipt.read_bytes()

    # A normal acquisition would reuse this receipt. Exercise the transfer
    # boundary directly to force a refused body with the same final name.
    serve([HTML], "application/pdf")
    with pytest.raises(ProviderResponseError, match="HTML"):
        await bridge.download_book(BOOK, str(tmp_path), filename="chosen.pdf")
    assert target.read_bytes() == PDF
    assert receipt.read_bytes() == original
    assert len(requests) == 2
    assert client.get_download_link.await_count == 2
    assert not any(p.name.startswith(".eapi-") for p in tmp_path.iterdir())

    # Direct EAPI callers also must preserve the final file, not just bridge callers.
    with pytest.raises(RuntimeError, match="HTML") as direct_error:
        await client.download_file(
            123, "offline-hash", str(tmp_path), filename="chosen.pdf"
        )
    assert target.read_bytes() == PDF
    assert receipt.read_bytes() == original
    assert not list(tmp_path.glob("*.part"))
    assert "offline-page-title-marker" not in str(direct_error.value)
    assert "offline-query-marker" not in str(direct_error.value)
    assert len(requests) == 3
    assert client.get_download_link.await_count == 3
    repeated = await acquire(tmp_path)
    assert repeated["transfer_skipped"] is True
    assert receipt.read_bytes() == original
    assert len(requests) == 3


@pytest.mark.asyncio
async def test_html_failure_envelope_is_closed(
    tmp_path, offline_download, monkeypatch, capsys
):
    client, requests, serve = offline_download
    serve([HTML], "application/pdf")
    monkeypatch.setattr(bridge, "_session_input", None)
    monkeypatch.setattr(bridge, "_source_router", None)
    # Auth setup is outside this transfer test: provide the already initialized client.
    monkeypatch.setattr(
        bridge, "initialize_eapi_client", AsyncMock(return_value=client)
    )
    args = {"book_details": BOOK, "output_dir": str(tmp_path)}
    monkeypatch.setattr(
        sys, "argv", ["python_bridge.py", "download_book", json.dumps(args)]
    )
    with pytest.raises(SystemExit) as stopped:
        await bridge.main()

    assert stopped.value.code == 1
    streams = capsys.readouterr()
    assert streams.out == ""
    envelope = json.loads(streams.err)
    assert envelope["details"] == {"reason": "protocol_error"}
    assert envelope["diagnostics"]["failure_kind"] != "auth_rejected"
    assert "offline-page-title-marker" not in streams.err
    assert "offline-query-marker" not in streams.err
    assert "offline-key" not in streams.err
    assert not list(tmp_path.glob("*.pdf"))
    assert len(requests) == 1
    client.get_download_link.assert_awaited_once_with(123, "offline-hash")


@pytest.mark.asyncio
async def test_public_acquire_html_failure_envelope_is_closed(
    tmp_path, offline_download, monkeypatch, capsys, caplog
):
    client, requests, serve = offline_download
    serve([HTML], "application/pdf")
    monkeypatch.setattr(bridge, "_session_input", None)
    monkeypatch.setattr(bridge, "_source_router", None)
    monkeypatch.setattr(
        bridge, "resolve_login", lambda: SimpleNamespace(origin="environment")
    )
    monkeypatch.setattr(
        bridge, "initialize_eapi_client", AsyncMock(return_value=client)
    )
    args = {"book_details": BOOK, "output_dir": str(tmp_path), "filename": "chosen.pdf"}
    monkeypatch.setattr(
        sys, "argv", ["python_bridge.py", "acquire_book", json.dumps(args)]
    )

    with pytest.raises(SystemExit) as stopped:
        await bridge.main()

    assert stopped.value.code == 1
    streams = capsys.readouterr()
    assert streams.out == ""
    envelope = json.loads(streams.err.strip().splitlines()[-1])
    assert envelope["details"] == {"reason": "protocol_error"}
    assert envelope["diagnostics"]["failure_kind"] != "auth_rejected"
    diagnostics = streams.err + caplog.text
    for marker in (
        "download.example.test",
        "api.example.test",
        "offline-page-title-marker",
        "token=offline-query-marker",
        "offline-query-marker",
        "offline-key",
    ):
        assert marker not in diagnostics
    assert not (tmp_path / "chosen.pdf").exists()
    record = json.loads((tmp_path / "chosen.pdf.acq.json").read_text())
    assert record["state"] == "intent"
    assert record["sha256"] is None
    assert record["bytes"] is None
    assert not list(tmp_path.glob(".eapi-*"))
    assert len(requests) == 1
    client.get_download_link.assert_awaited_once_with(123, "offline-hash")
