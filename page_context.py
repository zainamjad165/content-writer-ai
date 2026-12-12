"""Fetch and extract a bounded amount of text from public product pages."""
from __future__ import annotations

import ipaddress
import re
import socket
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import requests

MAX_PAGE_BYTES = 2 * 1024 * 1024
MAX_CONTEXT_CHARS = 12_000
REQUEST_TIMEOUT = 8
MAX_REDIRECTS = 3

REQUEST_HEADERS = {
    "Accept": "text/html,application/xhtml+xml;q=0.9",
    "Accept-Language": "en-US,en;q=0.8",
    "User-Agent": "ContentWriterAI/1.0 (+public product page text fetch)",
}

_BLOCKED_SUFFIXES = (".localhost", ".local", ".internal", ".test", ".invalid")
_SUPPRESSED_TAGS = {"script", "style", "noscript", "svg", "template", "iframe",
                    "nav", "footer"}
_VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
              "meta", "param", "source", "track", "wbr"}
_BLOCK_TAGS = {"address", "article", "aside", "blockquote", "br", "dd", "div", "dl",
               "dt", "figcaption", "figure", "h1", "h2", "h3", "h4", "h5", "h6",
               "hr", "li", "main", "ol", "p", "section", "table", "td", "th", "tr",
               "ul"}
_OFFER_RE = re.compile(
    r"\b(?:offer|save|discount|sale|free delivery|free shipping|limited.time)\b|"
    r"\b\d+(?:\.\d+)?\s*%\s*off\b",
    re.IGNORECASE,
)
_PRICE_RE = re.compile(r"(?:[$£€]|USD|GBP|EUR|PKR)\s?\d", re.IGNORECASE)


class PageFetchError(Exception):
    """A safe, user-facing error for a public page fetch failure."""


@dataclass(frozen=True)
class PageContext:
    title: str
    description: str
    headings: list[str]
    offers: list[str]
    visible_text: str
    text: str


class _VisibleTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._suppressed: list[str] = []
        self._line: list[str] = []
        self.lines: list[str] = []
        self.title_parts: list[str] = []
        self.headings: list[str] = []
        self.description = ""
        self.meta_title = ""
        self.price_details: list[str] = []
        self._capture_tag = ""
        self._capture_parts: list[str] = []

    @staticmethod
    def _clean(parts: list[str]) -> str:
        return re.sub(r"\s+", " ", " ".join(parts)).strip()

    def _flush_line(self) -> None:
        text = self._clean(self._line)
        if text:
            self.lines.append(text)
        self._line.clear()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key.lower(): (value or "") for key, value in attrs}
        if self._suppressed:
            if tag not in _VOID_TAGS:
                self._suppressed.append(tag)
            return
        if (tag in _SUPPRESSED_TAGS or "hidden" in values
                or values.get("aria-hidden", "").lower() == "true"):
            self._flush_line()
            if tag not in _VOID_TAGS:
                self._suppressed.append(tag)
            return
        if tag in _BLOCK_TAGS:
            self._flush_line()
        if tag == "meta":
            name = (values.get("name") or values.get("property") or "").lower()
            content = values.get("content", "").strip()
            if name in {"description", "og:description", "twitter:description"} and content:
                self.description = content
            elif name in {"og:title", "twitter:title"} and content:
                self.meta_title = content
            elif name in {"product:price:amount", "product:price:currency"} and content:
                self.price_details.append(f"{name.rsplit(':', 1)[-1]}: {content}")
        if tag == "title" or re.fullmatch(r"h[1-6]", tag):
            self._capture_tag = tag
            self._capture_parts = []

    def handle_endtag(self, tag: str) -> None:
        if self._suppressed:
            for index in range(len(self._suppressed) - 1, -1, -1):
                if self._suppressed[index] == tag:
                    del self._suppressed[index:]
                    break
            return
        if tag == self._capture_tag:
            text = self._clean(self._capture_parts)
            if text:
                if tag == "title":
                    self.title_parts.append(text)
                else:
                    self.headings.append(text)
            self._capture_tag = ""
            self._capture_parts = []
        if tag in _BLOCK_TAGS:
            self._flush_line()

    def handle_data(self, data: str) -> None:
        if self._suppressed or not data.strip():
            return
        self._line.append(data)
        if self._capture_tag:
            self._capture_parts.append(data)

    def close(self) -> None:
        super().close()
        self._flush_line()


def _validate_public_url(url: str, resolver=socket.getaddrinfo):
    if not isinstance(url, str) or not url.strip():
        raise PageFetchError("Enter a product or landing page URL first.")
    value = url.strip()
    if len(value) > 2048 or "\\" in value or any(ord(char) < 32 for char in value):
        raise PageFetchError("That URL is not valid. Check it and try again.")
    try:
        parsed = urlsplit(value)
        host = parsed.hostname
        port = parsed.port
    except ValueError:
        raise PageFetchError("That URL is not valid. Check it and try again.")
    if parsed.scheme.lower() not in {"http", "https"} or not host:
        raise PageFetchError("Use a complete public webpage link starting with http:// or https://.")
    if parsed.username is not None or parsed.password is not None:
        raise PageFetchError("For safety, webpage links cannot contain a username or password.")
    host = host.rstrip(".").lower()
    if (host in {"localhost", "local", "internal", "metadata.google.internal"}
            or any(host.endswith(suffix) for suffix in _BLOCKED_SUFFIXES)):
        raise PageFetchError("That address is blocked. Enter a public product webpage instead.")
    expected_port = 443 if parsed.scheme.lower() == "https" else 80
    if port not in (None, expected_port):
        raise PageFetchError("For safety, only standard public webpage ports are supported.")
    try:
        addresses = resolver(host, expected_port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise PageFetchError("The page could not be reached. Check the URL and try again.")
    if not addresses:
        raise PageFetchError("The page could not be reached. Check the URL and try again.")
    for address in addresses:
        try:
            ip = ipaddress.ip_address(address[4][0].split("%", 1)[0])
        except (ValueError, IndexError, TypeError):
            raise PageFetchError("That address could not be verified as a public webpage.")
        if not ip.is_global:
            raise PageFetchError("That address is blocked. Enter a public product webpage instead.")
    return parsed


def extract_page_context(html: str, max_chars: int = MAX_CONTEXT_CHARS) -> PageContext:
    parser = _VisibleTextParser()
    parser.feed(html)
    parser.close()
    visible_text = "\n".join(parser.lines)
    title = (parser.title_parts[0] if parser.title_parts else parser.meta_title)
    if not title and parser.headings:
        title = parser.headings[0]
    headings = list(dict.fromkeys(parser.headings))
    pricing = list(dict.fromkeys(line for line in parser.lines if _PRICE_RE.search(line)))
    offers = list(dict.fromkeys(line for line in parser.lines if _OFFER_RE.search(line)))
    sections = []
    if title:
        sections.append(f"Page title: {title}")
    if parser.description:
        sections.append(f"Meta description: {parser.description}")
    if headings:
        sections.append("Headings:\n" + "\n".join(f"- {heading}" for heading in headings))
    if parser.price_details:
        sections.append("Product price details:\n" + "\n".join(f"- {item}" for item in parser.price_details))
    if pricing:
        sections.append("Visible product pricing:\n" + "\n".join(f"- {item}" for item in pricing))
    if offers:
        sections.append("Visible prices and offers:\n" + "\n".join(f"- {item}" for item in offers))
    if visible_text:
        sections.append(f"Visible page text:\n{visible_text}")
    context = "\n\n".join(sections)
    if not context:
        raise PageFetchError("That page did not contain readable product details. Try another public page.")
    if max_chars < 1:
        raise ValueError("max_chars must be positive")
    if len(context) > max_chars:
        marker = "[Page text truncated]"
        if max_chars <= len(marker):
            context = marker[:max_chars]
        else:
            prefix = context[:max_chars - len(marker) - 1]
            if " " in prefix:
                prefix = prefix.rsplit(" ", 1)[0]
            context = prefix.rstrip() + "\n" + marker
    return PageContext(title, parser.description, headings, offers, visible_text, context)


def _read_response(response) -> bytes:
    content_length = response.headers.get("Content-Length", "")
    try:
        if content_length and int(content_length) > MAX_PAGE_BYTES:
            raise PageFetchError("That webpage is too large to read. Try a simpler product page.")
    except ValueError:
        pass
    chunks = []
    size = 0
    try:
        for chunk in response.iter_content(chunk_size=8192):
            if not chunk:
                continue
            size += len(chunk)
            if size > MAX_PAGE_BYTES:
                raise PageFetchError("That webpage is too large to read. Try a simpler product page.")
            chunks.append(chunk)
    except requests.RequestException:
        raise PageFetchError("The page could not be read. Check the link or try again.")
    return b"".join(chunks)


def fetch_page_context(url: str, http=requests, resolver=socket.getaddrinfo) -> PageContext:
    """Fetch only a bounded HTML response from a publicly routable HTTP(S) URL."""
    current_url = url
    for redirect_number in range(MAX_REDIRECTS + 1):
        parsed = _validate_public_url(current_url, resolver)
        try:
            response = http.get(
                current_url,
                headers=REQUEST_HEADERS,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
                stream=True,
            )
        except requests.RequestException:
            raise PageFetchError("The page could not be reached. Check the URL and try again.")
        status = response.status_code
        if status in {301, 302, 303, 307, 308}:
            location = response.headers.get("Location")
            response.close()
            if not location or redirect_number >= MAX_REDIRECTS:
                raise PageFetchError("The page redirected too many times or has an invalid redirect.")
            next_url = urljoin(current_url, location)
            try:
                next_scheme = urlsplit(next_url).scheme.lower()
            except ValueError:
                raise PageFetchError("The page redirected to an invalid URL.")
            if next_scheme not in {"http", "https"}:
                raise PageFetchError("The page redirected to an invalid URL.")
            if parsed.scheme.lower() == "https" and next_scheme != "https":
                raise PageFetchError("That page uses an unsafe redirect and was blocked.")
            current_url = next_url
            continue
        try:
            if status < 200 or status >= 300:
                raise PageFetchError(
                    f"The page could not be reached (HTTP {status}). Check the link or try another page."
                )
            content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if content_type and content_type not in {"text/html", "application/xhtml+xml"}:
                raise PageFetchError("That link does not point to an HTML webpage.")
            body = _read_response(response)
            encoding = getattr(response, "encoding", None) or "utf-8"
            try:
                html = body.decode(encoding, errors="replace")
            except LookupError:
                html = body.decode("utf-8", errors="replace")
            return extract_page_context(html)
        finally:
            response.close()
    raise PageFetchError("The page redirected too many times.")
