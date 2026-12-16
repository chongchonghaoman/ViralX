"""Search public Douyin posts without translating the user's phrase or using TikTok credentials."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import urljoin, urlsplit

import requests

from .public_discovery import BelowMinimum, DiscoveryError, index_results

POST = re.compile(r"https://(?:www\.douyin\.com|jingxuan\.douyin\.com/m)/video/([0-9]{15,21})/?(?:[?#].*)?")
_SHARE = "https://www.iesdouyin.com/share/video/{}/"
_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) AppleWebKit/605.1.15 "
       "(KHTML, like Gecko) Version/17.2 Mobile/15E148 Safari/604.1")
_HEADERS = {"User-Agent": _UA, "Referer": "https://www.iesdouyin.com/"}
_MAX_BYTES = 160 * 1024 * 1024


class IndexOnly(DiscoveryError):
    """Index references are useful to visitors, but never count as video evidence."""
    def __init__(self, candidates):
        super().__init__("搜到了抖音链接，暂时无法核实这些短视频或读取原片。可打开原帖查看，或换一个关键词。")
        self.candidates = candidates[:4]


def _match(query, text):
    def key(s):
        return re.sub(r"[\W_]", "", s.casefold())
    needle, haystack = key(query), key(text)
    if not needle:
        return 0
    if needle in haystack:
        # The search is for shootable references. Prefer concrete demos over
        # headlines with the same brand name before using engagement to break ties.
        return 11 if re.search(r"教程|测评|实测|演示|上手|开箱|一键|新功能|怎么用|使用方法", text) else 10
    # Allow e.g. “腾讯推出…元宝” while still requiring both parts of the phrase.
    words = re.findall(r"\w+", query.casefold())
    if len(words) > 1 and all(w in haystack for w in words):
        return 8
    if re.fullmatch(r"[\u4e00-\u9fff]{4}", needle) and needle[:2] in haystack and needle[2:] in haystack:
        return 7
    return 0


def _candidates(query, hits):
    posts = {}
    for row in hits:
        if not isinstance(row, dict):
            continue
        source = POST.fullmatch(str(row.get("url") or ""))
        if not source:
            continue
        title = re.sub(r"\s*-\s*抖音(?:精选)?\s*$", "", str(row.get("title") or ""))[:300]
        score = _match(query, title)
        if not score:
            continue
        vid = source[1]
        posts.setdefault(vid, dict(video_id=vid, platform="douyin", title=title,
                                   source_url="https://www.douyin.com/video/" + vid,
                                   discovery_source="douyin-index", search_relevance=score))
    return sorted(posts.values(), key=lambda v: -v["search_relevance"])[:8]


def _lookup(query, root, refresh):
    root.mkdir(parents=True, exist_ok=True)
    path = root / (hashlib.sha256(query.encode()).hexdigest() + ".json")
    for old in root.glob("*.json"):
        try:
            if time.time() - old.stat().st_mtime > 6 * 3600:
                old.unlink()
        except OSError:
            pass
    if not refresh and path.is_file():
        try:
            rows = _candidates(query, json.loads(path.read_text(encoding="utf8")))
            if rows:
                return rows
        except (OSError, ValueError, TypeError):
            pass
    rows = _candidates(query, index_results(query, "www.douyin.com/video", "抖音"))
    if rows:
        # Keep only public links and titles. Recheck the post itself on every search.
        safe = [{"url": r["source_url"], "title": r["title"]} for r in rows]
        path.write_text(json.dumps(safe, ensure_ascii=False), encoding="utf8")
    return rows


def _media_allowed(url):
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        return (parsed.scheme == "https" and not parsed.username and not parsed.password
                and parsed.port in (None, 443) and "\\" not in parsed.netloc and
                ((host == "aweme.snssdk.com" and parsed.path.startswith("/aweme/v1/play"))
                 or host.endswith((".douyinvod.com", ".douyincdn.com"))))
    except (ValueError, TypeError):
        return False


def _parse_post(html, vid):
    marker = re.search(r"window\._ROUTER_DATA\s*=\s*", html)
    if not marker:
        return None
    try:
        data = json.JSONDecoder().raw_decode(html, marker.end())[0]
        items = data["loaderData"]["video_(id)/page"]["videoInfoRes"]["item_list"]
        item = next((i for i in items if str(i.get("aweme_id")) == vid), None)
        if not item or item.get("images") or item.get("image_infos"):
            return None
        video = item["video"]
        media = next((url for url in video["play_addr"]["url_list"] if _media_allowed(url)), "")
        duration = float(video["duration"]) / 1000
        if not media or not 2 <= duration <= 180:
            return None
        stats = item.get("statistics") or {}
        return dict(title=str(item.get("desc") or "").strip()[:500],
                    author=str(item["author"]["nickname"])[:80], duration=duration,
                    likes=int(stats.get("digg_count") or 0), views=int(stats.get("play_count") or 0),
                    comments=int(stats.get("comment_count") or 0), shares=int(stats.get("share_count") or 0),
                    _media_transport_url=media)
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return None


def _share_page(vid):
    try:
        r = requests.get(_SHARE.format(vid), headers=_HEADERS, timeout=(4, 7), allow_redirects=False)
        if r.status_code == 200:
            return r.content.decode("utf8", "replace")
    except requests.RequestException:
        pass
    return ""


def _render_pages(ids):
    """Resolve JavaScript-rendered public pages in an ephemeral browser, never a user profile."""
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        return {}
    resolved = {}
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True)
            ctx = browser.new_context(user_agent=_UA, is_mobile=True, service_workers="block")
            # Only the public document is needed. No asset/CDN downloads from the browser.
            def route_request(route):
                req = route.request
                if req.resource_type == "document" and req.url.split("?")[0] in targets:
                    route.continue_()
                else:
                    route.abort()
            targets = {_SHARE.format(vid) for vid in ids}
            ctx.route("**/*", route_request)
            page = ctx.new_page()
            for vid in ids:
                try:
                    page.goto(_SHARE.format(vid), timeout=6000, wait_until="domcontentloaded")
                    page.wait_for_function("() => !!window._ROUTER_DATA", timeout=3200)
                    resolved[vid] = _parse_post(page.content(), vid)
                except Error:
                    break
            browser.close()
        except Error:
            pass
    return resolved


def _verify(posts):
    ids = [p["video_id"] for p in posts]
    with ThreadPoolExecutor(max_workers=2) as pool:
        pages = dict(zip(ids, pool.map(_share_page, ids)))
    verified = {vid: _parse_post(html, vid) for vid, html in pages.items()}
    dynamic = [vid for vid, html in pages.items() if html and "_ROUTER_DATA" not in html and "Please wait" in html]
    if dynamic:
        verified.update(_render_pages(dynamic))
    return verified


def original_post(vid):
    return _verify([{"video_id": vid}]).get(vid) or {}


def _media(url, dest=None):
    """Probe or stream the original public resource, validating every redirect."""
    headers = dict(_HEADERS)
    if dest is None:
        headers["Range"] = "bytes=0-511"
    try:
        for _ in range(4):
            if not _media_allowed(url):
                return False
            with requests.get(url, headers=headers, stream=True, timeout=(5, 10),
                              allow_redirects=False) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers["Location"])
                    continue
                if r.status_code != 200 and not (dest is None and r.status_code == 206):
                    return False
                size = int(r.headers.get("Content-Length") or 0)
                if size > _MAX_BYTES:
                    return False
                stream = r.iter_content(65536 if dest else 64)
                first = next(stream, b"")
                if first[4:8] != b"ftyp":
                    return False
                if dest is None:
                    return True
                dest.write(first)
                for chunk in stream:
                    if dest.tell() + len(chunk) > _MAX_BYTES:
                        return False
                    dest.write(chunk)
                return dest.tell() > 1024 and (not size or dest.tell() == size)
    except (requests.RequestException, OSError, ValueError):
        pass
    return False


def download(url, path):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        complete = _media(url, temp)
    if complete:
        os.replace(temp.name, path)
    else:
        Path(temp.name).unlink(missing_ok=True)
    return complete


def discover(keyword, minimum, cache_dir, refresh=False):
    query = keyword.strip()
    if not 1 <= len(query) <= 100 or "://" in query or not _match(query, query):
        raise DiscoveryError("请输入简短的抖音关键词，或直接粘贴视频链接。")
    candidates = _lookup(query, Path(cache_dir) / "douyin-index", refresh)
    if not candidates:
        raise DiscoveryError(f"公开索引中没有找到「{query}」相关的抖音视频，可换关键词或粘贴抖音链接。")
    matches, eligible = [], []
    for offset in range(0, len(candidates), 4):
        batch = candidates[offset:offset + 4]
        posts = _verify(batch)
        ready = []
        for candidate in batch:
            post = posts.get(candidate["video_id"])
            if not post or not (score := _match(query, post["title"])):
                continue
            row = {**candidate, **post, "search_relevance": score, "discovery_source": "douyin-public",
                   "hashtags": re.findall(r"#(\w+)", post["title"])[:20], "cover": ""}
            matches.append(row)
            if row["likes"] >= minimum:
                ready.append(row)
        with ThreadPoolExecutor(max_workers=2) as pool:
            probes = pool.map(_media, [r["_media_transport_url"] for r in ready])
            eligible.extend(row for row, playable in zip(ready, probes) if playable)
        if len(eligible) >= 2:
            break
    if matches and not any(row["likes"] >= minimum for row in matches):
        raise BelowMinimum(f"已核实 {len(matches)} 条抖音原帖，公开点赞数均未达到 {minimum:,} 或未显示。可单次放宽筛选。")
    if not eligible:
        raise IndexOnly(candidates)
    return eligible, query, ""
