"""Exercise the shared source staging and signature inference on offline transfers."""

import hashlib
import io
import zipfile
from pathlib import Path

import httpx
import pytest

from lib import python_bridge as bridge
from lib.sources.errors import ProviderResponseError


URL = "https://download.example.test/book.pdf?token=offline-query-marker"
FB2 = (
    b'<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0">'
    b"<body/></FictionBook>"
)
HTML = b"<html><title>offline-page-title-marker</title></html>"


@pytest.fixture
def source_download(monkeypatch, tmp_path):
    real_client = httpx.AsyncClient
    requests = []

    async def download(body, provider, *, md5=None):
        def handler(request):
            requests.append(request)
            return httpx.Response(
                200, content=body, headers={"content-type": "application/pdf"}
            )

        def offline_client(**kwargs):
            return real_client(transport=httpx.MockTransport(handler), **kwargs)

        monkeypatch.setattr(httpx, "AsyncClient", offline_client)
        return await bridge._download_url_to_file(
            URL,
            str(tmp_path),
            md5 or hashlib.md5(body).hexdigest(),
            provider,
            enforce_timeout=False,
        )

    return download, requests


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["libgen", "annas"])
@pytest.mark.parametrize(
    "body",
    [
        b" " * 4000 + HTML,
        b" " * 4090 + HTML,  # The closing > of <html> is byte 4096.
        b'<html lang="en">' + HTML,
        b"<head\n>" + HTML,
        b'<body class="x">' + HTML,
        b'<script src="x">' + HTML,
        b"<!-- comment -->" + HTML,
        b"<!-- comment -->plain text",
        b"<!-- comment --> <Other/>",
        b"<!-- comment --> <FictionBookish>",
        b"<!-- comment --> <FictionBook/>",
        b"<!-- comment --> <fictionbook>",
        b"<!-- comment -->plain text <FictionBook>",
        b"<!-- first --> <!-- second -->" + HTML,
        b"<!-- unclosed <FictionBook>",
        b"<!--><FictionBook>",
        b"<!---><FictionBook>",
        b"<!--" + b" " * 4092 + b"--><FictionBook>",
    ],
    ids=[
        "late-html",
        "html-ends-at-window",
        "html-attribute",
        "head-newline",
        "body-attribute",
        "script-attribute",
        "comment-html",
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
async def test_shared_refuses_html_before_publication(
    tmp_path, source_download, provider, body
):
    download, requests = source_download
    # Even a matching catalogue MD5 must not admit a refused body.
    with pytest.raises(ProviderResponseError) as caught:
        await download(body, provider)

    assert caught.value.reason == "protocol_error"
    assert list(tmp_path.iterdir()) == []
    assert len(requests) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["libgen", "annas"])
async def test_shared_html_refusal_precedes_md5_mismatch(
    tmp_path, source_download, provider
):
    download, requests = source_download
    with pytest.raises(ProviderResponseError) as caught:
        await download(HTML, provider, md5="0" * 32)

    assert caught.value.reason == "protocol_error"
    assert list(tmp_path.iterdir()) == []
    assert len(requests) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["libgen", "annas"])
@pytest.mark.parametrize(
    "body,extension,evidence",
    [
        (b"<!-- converter -->\n" + FB2, ".fb2", "signature"),
        (
            b"<!-- first --> \n<!-- second -->\t<FictionBook><body/></FictionBook>",
            ".fb2",
            "signature",
        ),
        (b"<!---->" + FB2, ".fb2", "signature"),
        (b"<htmlish quoted example", ".txt", "printable_text"),
        (b"<header>Literal text example", ".txt", "printable_text"),
        (b"<bodyguard quoted example", ".txt", "printable_text"),
        (b"<scripted quoted example", ".txt", "printable_text"),
        # The closing > of <html> is byte 4097, just outside the window.
        pytest.param(
            b" " * 4091 + b"<html> is a literal example in this text document.",
            ".txt",
            "printable_text",
            id="html-ends-just-outside-window",
        ),
    ],
)
async def test_shared_accepts_non_html(
    tmp_path, source_download, provider, body, extension, evidence
):
    download, requests = source_download
    result = await download(body, provider)

    assert Path(result).read_bytes() == body
    assert Path(result).suffix == extension
    assert result.extension_evidence == evidence
    assert list(tmp_path.iterdir()) == [Path(result)]
    assert len(requests) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["libgen", "annas"])
async def test_shared_epub_signature_overrides_pdf_metadata(source_download, provider):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as archive:
        archive.writestr("mimetype", "application/epub+zip")
    body = buffer.getvalue()
    download, requests = source_download
    result = await download(body, provider)

    assert Path(result).read_bytes() == body
    assert Path(result).suffix == ".epub"
    assert result.extension_evidence == "signature"
    assert len(requests) == 1
