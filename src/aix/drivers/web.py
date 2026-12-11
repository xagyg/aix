"""Web fetch driver: GET an http(s) URL and return its text."""

from __future__ import annotations

import ssl
import urllib.request
from html.parser import HTMLParser
from typing import Any, Mapping
from urllib.parse import urlparse

from ..model import ToolSpec

MAX_BYTES = 1_000_000
MAX_CHARS = 100_000


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip and data.strip():
            self.parts.append(data.strip())


def _ssl_context() -> ssl.SSLContext:
    """Verify certificates against the operating system's trust store (via ``truststore``) when it is installed.
    Python's own default can miss certificates that Windows trusts, which makes every https fetch fail."""
    try:
        import truststore
    except ImportError:
        return ssl.create_default_context()
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


class WebFetchDriver:
    spec = ToolSpec("web_fetch", "Fetch a web page (http or https) and return its text.",
                    {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]})

    def __init__(self, timeout: float = 20.0) -> None:
        self.timeout = timeout
        self._context = _ssl_context()

    def call(self, args: Mapping[str, Any]) -> Any:
        url = str(args["url"])
        if urlparse(url).scheme not in ("http", "https"):
            raise ValueError("only http and https URLs are allowed")
        request = urllib.request.Request(url, headers={"User-Agent": "aix/0.1"})
        with urllib.request.urlopen(request, timeout=self.timeout, context=self._context) as response:  # noqa: S310 - scheme checked
            body = response.read(MAX_BYTES)
            ctype = response.headers.get("Content-Type", "")
            charset = response.headers.get_content_charset() or "utf-8"
        text = body.decode(charset, errors="replace")
        if "html" in ctype:
            parser = _TextExtractor()
            parser.feed(text)
            text = "\n".join(parser.parts)
        return text if len(text) <= MAX_CHARS else text[:MAX_CHARS] + "\n[truncated]"
