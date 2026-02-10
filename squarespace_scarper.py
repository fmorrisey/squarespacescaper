#!/usr/bin/env python3
"""
squarespace_mirror.py

A pragmatic Squarespace-aware site mirroring script:
- Crawls internal pages (via sitemap.xml if available, otherwise link crawl)
- Downloads HTML, linked CSS/JS, images, fonts, and assets referenced inside CSS (url(...))
- Rewrites asset URLs in saved HTML/CSS to local relative paths (so you can open offline)
- Produces a "mirror/" folder that is a static snapshot you can mine for migration

Notes:
- This is NOT a perfect “export”; Squarespace pages are often rendered server-side with lots of shared assets.
- This is intended to get you 90% of the way: all content + media + styles in one local tree.

Usage:
  python squarespace_mirror.py --base https://www.forrestmorrisey.com --out mirror

Optional:
  --delay 0.5          (seconds between requests)
  --max-pages 500
  --no-sitemap         (force link crawl)
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional, Set, Tuple
from urllib.parse import urljoin, urlparse, urlunparse, urldefrag

import requests
from bs4 import BeautifulSoup

# -----------------------------
# Config / Utilities
# -----------------------------

SQUARESPACE_HINT_DOMAINS = (
    "static1.squarespace.com",
    "static.squarespace.com",
    "assets.squarespace.com",
)

ASSET_EXT_RE = re.compile(r"\.(css|js|png|jpg|jpeg|gif|webp|svg|ico|woff2?|ttf|eot|otf)(\?.*)?$", re.I)
CSS_URL_RE = re.compile(r"url\((?P<q>['\"]?)(?P<u>[^'\"\)]+)(?P=q)\)", re.I)

DEFAULT_UA = "Mozilla/5.0 (compatible; squarespace_mirror/1.0; +https://example.invalid)"


def safe_mkdir(p: Path) -> None:
    p.mkdir(parents=True, exist_ok=True)


def sha1(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:12]


def normalize_url(url: str) -> str:
    """Remove fragment, keep query."""
    u, _frag = urldefrag(url)
    return u


def is_http_url(url: str) -> bool:
    try:
        return urlparse(url).scheme in ("http", "https")
    except Exception:
        return False


def is_same_site(url: str, base_netloc: str) -> bool:
    try:
        return urlparse(url).netloc == base_netloc
    except Exception:
        return False


def looks_like_squarespace_asset(url: str) -> bool:
    netloc = urlparse(url).netloc.lower()
    return any(d in netloc for d in SQUARESPACE_HINT_DOMAINS)


def url_to_local_asset_path(url: str, assets_dir: Path) -> Path:
    parsed = urlparse(url)
    path = parsed.path
    ext = os.path.splitext(path)[1]

    # ALWAYS hash filename to avoid OS limits
    if ext and len(ext) <= 6:
        filename = f"{sha1(url)}{ext}"
    else:
        filename = f"{sha1(url)}.bin"

    return assets_dir / filename


def page_url_to_local_html_path(url: str, pages_dir: Path, base_netloc: str) -> Path:
    """
    Save each page as pages/<slug>.html:
    - /          => index.html
    - /foo       => foo.html
    - /foo/bar   => foo-bar.html
    Also include a hash suffix when query exists.
    """
    parsed = urlparse(url)
    if parsed.netloc != base_netloc:
        raise ValueError("Not a same-site page URL")

    path = parsed.path or "/"
    if path == "/":
        slug = "index"
    else:
        slug = path.strip("/").replace("/", "-")
        if not slug:
            slug = "index"

    if parsed.query:
        slug = f"{slug}-{sha1(parsed.query)}"

    return pages_dir / f"{slug}.html"


@dataclass
class MirrorPaths:
    root: Path
    pages: Path
    assets: Path
    meta: Path


# -----------------------------
# Fetching / Saving
# -----------------------------

class Fetcher:
    def __init__(self, session: requests.Session, delay: float, timeout: float):
        self.session = session
        self.delay = delay
        self.timeout = timeout

    def get(self, url: str) -> requests.Response:
        resp = self.session.get(url, timeout=self.timeout, allow_redirects=True)
        time.sleep(self.delay)
        resp.raise_for_status()
        return resp


def save_bytes(path: Path, data: bytes) -> None:
    safe_mkdir(path.parent)
    path.write_bytes(data)


def save_text(path: Path, text: str) -> None:
    safe_mkdir(path.parent)
    path.write_text(text, encoding="utf-8")


def sniff_is_html(resp: requests.Response) -> bool:
    ct = (resp.headers.get("Content-Type") or "").lower()
    return "text/html" in ct or ct.startswith("text/html")


def sniff_is_css(resp: requests.Response) -> bool:
    ct = (resp.headers.get("Content-Type") or "").lower()
    return "text/css" in ct or resp.url.lower().endswith(".css")


# -----------------------------
# Sitemap parsing
# -----------------------------

def try_get_sitemap_urls(fetcher: Fetcher, base: str) -> Optional[Set[str]]:
    candidates = [
        urljoin(base, "/sitemap.xml"),
        urljoin(base, "/sitemap-index.xml"),
    ]
    for s in candidates:
        try:
            resp = fetcher.get(s)
            xml = resp.text
            if "<urlset" not in xml and "<sitemapindex" not in xml:
                continue
            soup = BeautifulSoup(xml, "xml")
            urls: Set[str] = set()

            # sitemapindex -> nested sitemaps
            smaps = [loc.get_text(strip=True) for loc in soup.find_all("loc")]
            if soup.find("sitemapindex"):
                for loc in smaps:
                    try:
                        sub = fetcher.get(loc).text
                        sub_soup = BeautifulSoup(sub, "xml")
                        for u in sub_soup.find_all("loc"):
                            urls.add(normalize_url(u.get_text(strip=True)))
                    except Exception:
                        continue
                return urls if urls else None

            # urlset
            for loc in smaps:
                urls.add(normalize_url(loc))
            return urls if urls else None
        except Exception:
            continue
    return None


# -----------------------------
# HTML parsing & asset collection
# -----------------------------

def extract_links_and_assets(html: str, page_url: str) -> Tuple[Set[str], Set[str], Set[str]]:
    """
    Returns:
      - internal links (potential pages)
      - asset URLs (css/js/img/fonts/etc)
      - css URLs specifically (to parse url(...) inside CSS later)
    """
    soup = BeautifulSoup(html, "html.parser")

    internal_links: Set[str] = set()
    asset_urls: Set[str] = set()
    css_urls: Set[str] = set()

    # <a href>
    for a in soup.select("a[href]"):
        href = a.get("href", "").strip()
        if not href or href.startswith(("mailto:", "tel:", "javascript:")):
            continue
        abs_url = normalize_url(urljoin(page_url, href))
        internal_links.add(abs_url)

    # <link rel="stylesheet" href=...>
    for link in soup.select('link[rel~="stylesheet"][href]'):
        href = link.get("href", "").strip()
        if not href:
            continue
        abs_url = normalize_url(urljoin(page_url, href))
        asset_urls.add(abs_url)
        css_urls.add(abs_url)

    # Preload fonts/assets
    for link in soup.select('link[rel="preload"][href]'):
        href = link.get("href", "").strip()
        if not href:
            continue
        abs_url = normalize_url(urljoin(page_url, href))
        asset_urls.add(abs_url)

    # <script src>
    for s in soup.select("script[src]"):
        src = s.get("src", "").strip()
        if not src:
            continue
        abs_url = normalize_url(urljoin(page_url, src))
        asset_urls.add(abs_url)

    # <img src> and <source srcset>
    for img in soup.select("img[src]"):
        src = img.get("src", "").strip()
        if not src:
            continue
        abs_url = normalize_url(urljoin(page_url, src))
        asset_urls.add(abs_url)

    for srcset_tag in soup.select("source[srcset], img[srcset]"):
        srcset = (srcset_tag.get("srcset") or "").strip()
        if not srcset:
            continue
        # srcset can be "url 1x, url 2x"
        parts = [p.strip().split(" ")[0] for p in srcset.split(",") if p.strip()]
        for p in parts:
            abs_url = normalize_url(urljoin(page_url, p))
            asset_urls.add(abs_url)

    # Inline style url(...) (background images)
    for tag in soup.select("[style]"):
        style = tag.get("style") or ""
        for m in CSS_URL_RE.finditer(style):
            u = m.group("u").strip()
            if u.startswith("data:"):
                continue
            abs_url = normalize_url(urljoin(page_url, u))
            asset_urls.add(abs_url)

    return internal_links, asset_urls, css_urls


def extract_urls_from_css(css_text: str, css_url: str) -> Set[str]:
    urls: Set[str] = set()
    for m in CSS_URL_RE.finditer(css_text):
        u = m.group("u").strip()
        if not u or u.startswith("data:"):
            continue
        abs_url = normalize_url(urljoin(css_url, u))
        urls.add(abs_url)
    return urls


# -----------------------------
# Rewriting saved HTML/CSS to local assets
# -----------------------------

def rewrite_html_assets(html: str, page_url: str, base: str, paths: MirrorPaths, url_map: dict[str, str]) -> str:
    soup = BeautifulSoup(html, "html.parser")

    def rewrite_attr(tag, attr: str):
        v = tag.get(attr)
        if not v:
            return
        abs_url = normalize_url(urljoin(page_url, v))
        if abs_url in url_map:
            tag[attr] = url_map[abs_url]

    for tag in soup.select('link[href]'):
        rewrite_attr(tag, "href")
    for tag in soup.select('script[src]'):
        rewrite_attr(tag, "src")
    for tag in soup.select('img[src]'):
        rewrite_attr(tag, "src")

    # srcset rewriting
    for tag in soup.select("source[srcset], img[srcset]"):
        srcset = tag.get("srcset") or ""
        if not srcset:
            continue
        items = []
        for part in srcset.split(","):
            part = part.strip()
            if not part:
                continue
            bits = part.split()
            u = bits[0]
            abs_url = normalize_url(urljoin(page_url, u))
            if abs_url in url_map:
                bits[0] = url_map[abs_url]
            items.append(" ".join(bits))
        tag["srcset"] = ", ".join(items)

    # inline style url(...)
    for tag in soup.select("[style]"):
        style = tag.get("style") or ""
        def repl(m):
            q = m.group("q") or ""
            u = m.group("u").strip()
            if u.startswith("data:"):
                return m.group(0)
            abs_url = normalize_url(urljoin(page_url, u))
            if abs_url in url_map:
                return f"url({q}{url_map[abs_url]}{q})"
            return m.group(0)

        tag["style"] = CSS_URL_RE.sub(repl, style)

    return str(soup)


def rewrite_css_assets(css_text: str, css_url: str, url_map: dict[str, str]) -> str:
    def repl(m):
        q = m.group("q") or ""
        u = m.group("u").strip()
        if u.startswith("data:"):
            return m.group(0)
        abs_url = normalize_url(urljoin(css_url, u))
        if abs_url in url_map:
            return f"url({q}{url_map[abs_url]}{q})"
        return m.group(0)

    return CSS_URL_RE.sub(repl, css_text)


# -----------------------------
# Main mirroring
# -----------------------------

def mirror_site(base: str, out_dir: Path, delay: float, timeout: float, max_pages: int, use_sitemap: bool) -> None:
    base = base.rstrip("/")
    parsed_base = urlparse(base)
    if parsed_base.scheme not in ("http", "https") or not parsed_base.netloc:
        raise ValueError("--base must be a full URL like https://example.com")

    paths = MirrorPaths(
        root=out_dir,
        pages=out_dir / "pages",
        assets=out_dir / "assets",
        meta=out_dir / "meta",
    )
    safe_mkdir(paths.pages)
    safe_mkdir(paths.assets)
    safe_mkdir(paths.meta)

    session = requests.Session()
    session.headers.update({"User-Agent": DEFAULT_UA})
    fetcher = Fetcher(session=session, delay=delay, timeout=timeout)

    base_netloc = parsed_base.netloc
    url_map: dict[str, str] = {}  # remote -> local rel path (from pages/)
    fetched_assets: Set[str] = set()
    fetched_pages: Set[str] = set()

    # Seed URLs
    to_visit: list[str] = []
    if use_sitemap:
        sm = try_get_sitemap_urls(fetcher, base)
        if sm:
            to_visit = sorted([u for u in sm if is_same_site(u, base_netloc)])
    if not to_visit:
        to_visit = [base + "/"]

    # Crawl
    queue: list[str] = to_visit[:]
    while queue and len(fetched_pages) < max_pages:
        page_url = normalize_url(queue.pop(0))
        if page_url in fetched_pages:
            continue
        if not is_same_site(page_url, base_netloc):
            continue

        try:
            resp = fetcher.get(page_url)
        except Exception as e:
            print(f"[WARN] page fetch failed: {page_url} ({e})")
            fetched_pages.add(page_url)
            continue

        if not sniff_is_html(resp):
            fetched_pages.add(page_url)
            continue

        html = resp.text
        fetched_pages.add(page_url)

        internal_links, asset_urls, css_urls = extract_links_and_assets(html, page_url)

        # Enqueue internal links that look like pages (skip obvious assets)
        for u in internal_links:
            if not is_same_site(u, base_netloc):
                continue
            if ASSET_EXT_RE.search(urlparse(u).path or ""):
                continue
            if u not in fetched_pages and u not in queue:
                queue.append(u)

        # Download assets referenced directly in HTML
        for aurl in sorted(asset_urls):
            if not is_http_url(aurl):
                continue
            if aurl in fetched_assets:
                continue
            local_path = url_to_local_asset_path(aurl, paths.assets)
            # store mapping relative to pages directory
            rel = os.path.relpath(local_path, paths.pages)
            url_map[aurl] = rel.replace(os.sep, "/")
            try:
                aresp = fetcher.get(aurl)
                save_bytes(local_path, aresp.content)
                fetched_assets.add(aurl)
            except Exception as e:
                print(f"[WARN] asset fetch failed: {aurl} ({e})")
                continue

        # Parse CSS files for url(...) assets (fonts/backgrounds)
        for css_url in sorted(css_urls):
            if css_url not in fetched_assets:
                continue  # if CSS failed to fetch, skip
            css_local = url_to_local_asset_path(css_url, paths.assets)
            if not css_local.exists():
                continue
            try:
                css_text = css_local.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue

            css_asset_urls = extract_urls_from_css(css_text, css_url)
            for aurl in sorted(css_asset_urls):
                if not is_http_url(aurl):
                    continue
                if aurl in fetched_assets:
                    continue
                local_path = url_to_local_asset_path(aurl, paths.assets)
                rel = os.path.relpath(local_path, paths.pages)
                url_map[aurl] = rel.replace(os.sep, "/")
                try:
                    aresp = fetcher.get(aurl)
                    save_bytes(local_path, aresp.content)
                    fetched_assets.add(aurl)
                except Exception as e:
                    print(f"[WARN] css-asset fetch failed: {aurl} ({e})")
                    continue

            # rewrite CSS to local for url(...) references
            rewritten_css = rewrite_css_assets(css_text, css_url, url_map)
            save_text(css_local, rewritten_css)

        # Rewrite HTML to local assets and save
        rewritten_html = rewrite_html_assets(html, page_url, base, paths, url_map)
        out_html_path = page_url_to_local_html_path(page_url, paths.pages, base_netloc)
        save_text(out_html_path, rewritten_html)

        print(f"[OK] saved page: {page_url} -> {out_html_path.relative_to(paths.root)}")

    # Save crawl metadata
    save_text(paths.meta / "pages.txt", "\n".join(sorted(fetched_pages)))
    save_text(paths.meta / "assets.txt", "\n".join(sorted(fetched_assets)))
    save_text(paths.meta / "url_map.jsonl", "\n".join([f"{k}\t{v}" for k, v in sorted(url_map.items())]))

    print("\nDone.")
    print(f"- Pages:  {len(fetched_pages)}")
    print(f"- Assets: {len(fetched_assets)}")
    print(f"- Output: {paths.root.resolve()}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="Base URL (e.g. https://www.forrestmorrisey.com)")
    ap.add_argument("--out", default="mirror", help="Output directory (default: mirror)")
    ap.add_argument("--delay", type=float, default=0.4, help="Delay between requests in seconds (default: 0.4)")
    ap.add_argument("--timeout", type=float, default=20.0, help="Request timeout seconds (default: 20)")
    ap.add_argument("--max-pages", type=int, default=500, help="Max pages to crawl (default: 500)")
    ap.add_argument("--no-sitemap", action="store_true", help="Disable sitemap usage and crawl from homepage links")
    args = ap.parse_args()

    out_dir = Path(args.out)
    safe_mkdir(out_dir)

    mirror_site(
        base=args.base,
        out_dir=out_dir,
        delay=args.delay,
        timeout=args.timeout,
        max_pages=args.max_pages,
        use_sitemap=not args.no_sitemap,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
