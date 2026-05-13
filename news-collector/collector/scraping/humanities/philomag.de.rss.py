from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List, Optional
from urllib.parse import unquote, urlparse, urlunparse

import feedparser
import re
import requests
from bs4 import BeautifulSoup

try:  # pragma: no cover - allow running as a script
    from .._datetime import normalize_published_datetime
except ImportError:  # pragma: no cover - fallback for direct execution
    import importlib.util
    import sys
    from pathlib import Path

    helper_path = Path(__file__).resolve().parents[1] / "_datetime.py"
    module_name = "scraping_datetime_helper"
    helper = sys.modules.get(module_name)
    if helper is None:
        spec = importlib.util.spec_from_file_location(module_name, helper_path)
        helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helper)
        sys.modules[module_name] = helper
    normalize_published_datetime = helper.normalize_published_datetime

RSS_URL = "https://www.philomag.de/rss.xml"
SOURCE = "philomag.de"
CATEGORY = "humanities"

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)


_DETAIL_CACHE: dict[str, str] = {}


def _clean_text(text: str) -> str:
    s = re.sub(r"\r\n?", "\n", text)
    s = re.sub(r"\u00a0", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    s = "\n".join(line.rstrip() for line in s.splitlines())
    return s.strip()


def _html_to_text(html: str) -> str:
    soup = BeautifulSoup(html or "", "html.parser")
    for tag in soup.find_all([
        "script",
        "style",
        "noscript",
        "svg",
        "img",
        "video",
        "figure",
        "iframe",
        "form",
        "header",
        "footer",
        "nav",
        "aside",
    ]):
        tag.decompose()
    text = soup.get_text("\n", strip=True)
    return _clean_text(text)


def _canonical_url(url: str) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlparse(raw)
    except Exception:
        return raw

    path = unquote(parsed.path or "")
    lower_path = path.lower()
    marker = "/index.php/"
    while marker in lower_path:
        idx = lower_path.find(marker)
        path = path[:idx] + "/" + path[idx + len(marker):]
        lower_path = path.lower()
    if lower_path.endswith("/index.php"):
        path = path[: -len("/index.php")] or "/"
    if len(path) > 1:
        path = path.rstrip("/")

    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            path,
            "",
            parsed.query,
            "",
        )
    )


def fetch_feed(url: str = RSS_URL):
    d = feedparser.parse(url)
    if getattr(d, "bozo", False):
        print(f"解析 RSS 时可能有问题: {url} ({SOURCE}) ->", getattr(d, "bozo_exception", None))
    return d


def _parse_dt(entry: Any) -> Optional[datetime]:
    for key in ("published_parsed", "updated_parsed"):
        st = getattr(entry, key, None)
        if st:
            try:
                return datetime(*st[:6], tzinfo=timezone.utc)
            except Exception:
                pass
    for key in ("published", "updated"):
        raw = entry.get(key)
        if not raw:
            continue
        try:
            dt = parsedate_to_datetime(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except Exception:
            try:
                dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)
            except Exception:
                continue
    return None


def _extract_content(entry: Any) -> str:
    content_list = entry.get("content")
    if isinstance(content_list, list) and content_list:
        html = content_list[0].get("value") or ""
        return _html_to_text(html)
    sd = entry.get("summary_detail") or {}
    if isinstance(sd, dict) and sd.get("value"):
        # summary_detail may already be text/plain
        val = sd.get("value") or ""
        ctype = (sd.get("type") or "").lower()
        return _clean_text(val) if ctype.startswith("text/") else _html_to_text(val)
    summary = entry.get("summary")
    if isinstance(summary, str) and summary:
        return _html_to_text(summary)
    return ""


def collect_entries(feed: Any, limit: int = 10) -> List[Dict[str, str]]:
    items: List[Dict[str, str]] = []
    sortable: List[tuple[datetime, Dict[str, str]]] = []
    _DETAIL_CACHE.clear()
    for e in getattr(feed, "entries", []):
        title = (e.get("title") or "").strip()
        link = _canonical_url(e.get("link") or "")
        if not title or not link:
            continue
        dt = _parse_dt(e)
        raw = e.get("published") or e.get("updated") or ""
        published = normalize_published_datetime(dt, raw)

        detail = _extract_content(e)
        if detail:
            _DETAIL_CACHE[link] = detail

        data = {
            "title": title,
            "url": link,
            "published": published,
            "source": SOURCE,
            "category": CATEGORY,
        }
        sort_key = dt or datetime.min.replace(tzinfo=timezone.utc)
        sortable.append((sort_key, data))

    sortable.sort(key=lambda x: x[0], reverse=True)
    for _, data in sortable[:limit]:
        items.append(data)
    return items


def process_entries(feed: Any) -> List[Dict[str, str]]:
    return collect_entries(feed, limit=50)


def _pick_main(soup: BeautifulSoup):
    selectors = [
        # Guessed/typical article containers
        "article .article-body",
        "article .content",
        "article .c-article__content",
        "article",
        "main .content",
        "div.article",
        ".content",
    ]
    for sel in selectors:
        node = soup.select_one(sel)
        if node and node.get_text(strip=True):
            return node
    return soup.body or soup


def fetch_article_detail(url: str) -> str:
    canonical_url = _canonical_url(url)
    cached = _DETAIL_CACHE.get(canonical_url)
    if cached:
        return cached

    # Fallback 1: re-fetch feed and search by link
    try:
        d = fetch_feed(RSS_URL)
        for e in getattr(d, "entries", []):
            if _canonical_url(e.get("link") or "") == canonical_url:
                detail = _extract_content(e)
                if detail:
                    _DETAIL_CACHE[canonical_url] = detail
                    return detail
    except Exception:
        pass

    # Fallback 2: final attempt by fetching the article page
    resp = requests.get(canonical_url or url, headers={"User-Agent": UA}, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    for tag in soup.find_all([
        "script",
        "style",
        "noscript",
        "svg",
        "img",
        "video",
        "figure",
        "iframe",
        "header",
        "footer",
        "nav",
        "aside",
        "form",
    ]):
        tag.decompose()
    main = _pick_main(soup)
    text = main.get_text("\n", strip=True)
    return _clean_text(text)


def main(limit: int = 10) -> None:
    feed = fetch_feed(RSS_URL)
    items = collect_entries(feed, limit=limit)
    for it in items[:10]:
        print(it["published"], "-", it["title"], "-", it["url"])


if __name__ == "__main__":
    main()
