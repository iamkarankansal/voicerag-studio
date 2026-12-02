"""Turn links / files / pasted text into clean Documents."""

from __future__ import annotations

import io
import logging
import re
from collections import deque
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlparse

import httpx

from ..config import get_settings
from ..rag.chunking import Document

log = logging.getLogger(__name__)

USER_AGENT = "VoiceRAG-Studio/1.0 (+knowledge-base ingester)"
SKIP_EXT = re.compile(
    r"\.(png|jpe?g|gif|svg|webp|ico|css|js|json|xml|zip|gz|tar|mp[34]|wav|avi|mov|woff2?|ttf|eot|exe|dmg)$",
    re.I,
)


# ---------------- files ----------------
def extract_pdf(data: bytes, title: str) -> list[Document]:
    import pymupdf

    docs: list[Document] = []
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        for i, page in enumerate(pdf, start=1):
            text = page.get_text("text")
            if text.strip():
                docs.append(Document(text=text, title=title, page=i))
    return docs


def extract_docx(data: bytes, title: str) -> list[Document]:
    import docx

    d = docx.Document(io.BytesIO(data))
    parts = [p.text for p in d.paragraphs if p.text.strip()]
    for table in d.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return [Document(text="\n\n".join(parts), title=title)]


def extract_plain(data: bytes, title: str) -> list[Document]:
    for enc in ("utf-8", "utf-16", "latin-1"):
        try:
            return [Document(text=data.decode(enc), title=title)]
        except UnicodeDecodeError:
            continue
    return []


SUPPORTED_UPLOADS = {".pdf", ".docx", ".txt", ".md", ".markdown"}


def extract_file(path: str | Path, title: str) -> list[Document]:
    p = Path(path)
    data = p.read_bytes()
    ext = p.suffix.lower()
    if ext == ".pdf":
        return extract_pdf(data, title)
    if ext == ".docx":
        return extract_docx(data, title)
    if ext in {".txt", ".md", ".markdown"}:
        return extract_plain(data, title)
    raise ValueError(f"Unsupported file type: {ext}")


# ---------------- web ----------------
class _LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)


def _same_site(a: str, b: str) -> bool:
    ha, hb = urlparse(a).netloc.lower(), urlparse(b).netloc.lower()
    return ha.removeprefix("www.") == hb.removeprefix("www.")


def _extract_links(html: str, base: str) -> list[str]:
    parser = _LinkParser()
    try:
        parser.feed(html)
    except Exception:
        return []
    out = []
    for href in parser.links:
        if href.startswith(("mailto:", "tel:", "javascript:")):
            continue
        url, _ = urldefrag(urljoin(base, href))
        if url.startswith(("http://", "https://")) and not SKIP_EXT.search(urlparse(url).path):
            out.append(url)
    return out


def _html_to_doc(html: str, url: str) -> Document | None:
    import trafilatura

    text = trafilatura.extract(html, url=url, include_comments=False, include_tables=True, favor_recall=True)
    if not text or not text.strip():
        return None
    meta = trafilatura.extract_metadata(html, default_url=url)
    title = (meta.title if meta and meta.title else None) or url
    return Document(text=text, title=title, url=url)


def crawl(start_url: str, depth: int = 0, max_pages: int | None = None) -> list[Document]:
    """BFS crawl that stays on the same site. depth=0 -> only the given page."""
    s = get_settings()
    max_pages = max_pages or s.crawl_max_pages
    seen: set[str] = {start_url}
    queue: deque[tuple[str, int]] = deque([(start_url, 0)])
    docs: list[Document] = []
    errors: list[str] = []

    with httpx.Client(
        follow_redirects=True, timeout=s.crawl_timeout_s, headers={"User-Agent": USER_AGENT}
    ) as client:
        while queue and len(docs) < max_pages:
            url, d = queue.popleft()
            try:
                r = client.get(url)
                r.raise_for_status()
            except Exception as e:  # keep crawling other pages
                errors.append(f"{url}: {e}")
                continue
            ctype = r.headers.get("content-type", "").lower()
            if "pdf" in ctype or url.lower().endswith(".pdf"):
                docs.extend(extract_pdf(r.content, Path(urlparse(url).path).name or url))
                continue
            if "html" not in ctype and "text" not in ctype:
                continue
            html = r.text
            doc = _html_to_doc(html, str(r.url))
            if doc:
                docs.append(doc)
            if d < depth:
                for link in _extract_links(html, str(r.url)):
                    if link not in seen and _same_site(link, start_url):
                        seen.add(link)
                        queue.append((link, d + 1))

    if not docs:
        raise RuntimeError("Could not extract any readable text. " + ("; ".join(errors[:3]) if errors else ""))
    return docs
