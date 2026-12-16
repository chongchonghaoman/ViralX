"""Discover canonical TikTok posts in the public web index, then verify each on TikTok.

Only the search phrase goes to the index. Never trust its engagement, media URLs or
free-form snippets. Store a bounded cache of public links, not customer briefs.
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import time
import unicodedata

import requests

from . import local_vision
from .tiktok_viral_analyzer import TikTokViralAnalyzer

_ENDPOINT = "https://mcp.exa.ai/mcp?tools=web_search_advanced_exa"
_POST = re.compile(r"https://www\.tiktok\.com/@([a-zA-Z0-9_.]{1,32})/video/([0-9]{15,21})/?(?:[?#].*)?")
_ALIASES = {
    "腾讯元宝": "tencent yuanbao",
    "咖啡磨豆机": "coffee grinder", "磨豆机": "coffee grinder", "咖啡机": "coffee maker",
    "露营灯": "camping lantern", "景观灯": "landscape lighting", "庭院灯": "garden lights",
    "太阳能庭院灯": "solar garden lights", "壁灯": "wall sconces", "画灯": "picture lights",
    "保温杯": "insulated tumbler", "筋膜枪": "massage gun", "空气炸锅": "air fryer",
}
_TTL = 6 * 3600
_HALL = "hall effect keyboard"
_KEYBOARD_QUERY = re.compile(
    r"(?:(?:电竞|游戏)?(?:磁轴|磁性轴|霍尔(?:效应)?(?:磁轴|轴)?)(?:电竞|游戏)?键盘|磁轴|"
    r"(?:hall(?:effect)?|magnetic(?:axis|switch(?:es)?)?|he)(?:gaming)?keyboards?)"
)
_SYNONYMS = {
    _HALL: ("magnetic switch keyboard", "magnetic axis keyboard"),
    "picture lights": ("art lights",),
    "coffee grinder": ("coffee mill",),
    "camping lantern": ("camping light",),
    "insulated tumbler": ("insulated travel mug",),
}


class DiscoveryError(Exception):
    pass


class BelowMinimum(DiscoveryError):
    pass


def enabled():
    return os.getenv("VIRALX_PUBLIC_DISCOVERY") == "1" and os.getenv("VIRALX_RUNTIME") != "edgeone"


def search_phrase(keyword):
    phrase = " ".join(unicodedata.normalize("NFKC", keyword).lower().split()).lstrip("#")
    if not 1 <= len(phrase) <= 100 or "://" in phrase:
        raise DiscoveryError("请输入简短的产品名称，例如照画灯或 coffee grinder。")
    if phrase in _ALIASES:
        return _ALIASES[phrase]
    if _KEYBOARD_QUERY.fullmatch(re.sub(r"[\s_-]+", "", phrase)):
        return _HALL
    if re.fullmatch(r"照画灯|壁画灯|画框灯|picture lights?", phrase):
        return "picture lights"
    if re.search(r"[\u4e00-\u9fff]", phrase):
        translated = local_vision.english_query(phrase)
        if translated and _KEYBOARD_QUERY.fullmatch(re.sub(r"[\s_-]+", "", translated)):
            return _HALL
        return translated or phrase
    return phrase


def _score(query, text):
    text = text.casefold()
    compact = re.sub(r"[\W_]+", "", text)
    if query == _HALL:
        # A magnetic case, removable top frame or wrist rest is not switch evidence.
        if "磁轴键盘" in compact or "霍尔键盘" in compact:
            return 10
        board = any(term in compact for term in ("keyboard", "keeb", "键盘"))
        if board and any(term in compact for term in ("halleffect", "magneticswitch", "磁轴", "霍尔轴")):
            return 10
        if re.search(r"wooting(?:60|80|two)he|falchionacehfx", compact):
            return 9
        if board and "rapidtrigger" in compact and re.search(r"(?:\d{2,3}|#)he\b|#hekeyboard", text):
            return 7
        return 0
    if query == "picture lights":
        if TikTokViralAnalyzer.PICTURE_LIGHT_NEGATIVE.search(text):
            return 0
        if re.search(r"(?<![a-z])(?:picture|painting|gallery|art(?:work)?)\s*lights?\b", text):
            return 9
        return TikTokViralAnalyzer._search_relevance({"title": text}, "picture-light-fixture")[0]
    terms = [word for word in re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]+", query) if word not in {"a", "the", "for", "and"}]
    if not terms:
        return 0
    terms = [word.removesuffix("s") if len(word) > 3 else word for word in terms]
    if any(re.sub(r"[\W_]+", "", alt) in compact for alt in _SYNONYMS.get(query, ())):
        return 8
    if "".join(terms) in compact:
        return 9
    hits = sum(word in compact for word in terms)
    return 6 if hits == len(terms) else 0


def _index(query):
    return index_links(query, index_results(query, "www.tiktok.com", "TikTok"))


def index_results(query, domain, platform):
    """Return untrusted index hits. Only provider-specific validation may promote them."""
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": "web_search_advanced_exa", "arguments": {
            "query": query, "includeDomains": [domain], "numResults": 40,
            "textMaxCharacters": 550,
        },
    }}
    unavailable = f"{platform} 公开索引暂时不可用，请稍后重试。"
    for attempt in range(2):
        try:
            res = requests.post(_ENDPOINT, json=body, headers={"Accept": "application/json, text/event-stream"},
                                timeout=(8, 28), allow_redirects=False)
            if res.status_code == 429:
                raise DiscoveryError("公开索引触发频率限制，请稍后重试。")
            res.raise_for_status()
            for line in res.content.decode("utf-8").splitlines():
                if not line.startswith(("data:", "{")):
                    continue
                packet = json.loads(line.removeprefix("data:").strip())
                for entry in packet.get("result", {}).get("content", []):
                    text = entry.get("text", "")
                    if "rate limit" in text[:180].lower() and not text.startswith("{"):
                        raise DiscoveryError("公开索引触发频率限制，请稍后重试。")
                    if text.startswith("{"):
                        results = json.loads(text).get("results")
                        if isinstance(results, list):
                            return results
            break
        except requests.ConnectionError:
            if attempt:
                break
        except (requests.RequestException, ValueError, AttributeError, TypeError):
            break
    raise DiscoveryError(unavailable)


def index_links(query, results):
    ranks = {}
    for row in results:
        if not isinstance(row, dict):
            continue
        post = _POST.fullmatch(str(row.get("url") or ""))
        if post:
            url = f"https://www.tiktok.com/@{post[1]}/video/{post[2]}"
            score = _score(query, f"{row.get('title', '')} {row.get('text', '')}")
            ranks[url] = max(ranks.get(url, 0), score)
    return sorted(ranks, key=ranks.get, reverse=True)[:8]


def _post_data(query, url, source, info):
    post = _POST.fullmatch(url)
    if not post or str(info.get("id") or info.get("video_id")) != post[2]:
        return None
    try:
        desc = str(info.get("description") or info.get("title") or "").strip()
        score = _score(query, desc)
        duration = float(info.get("duration") or 0)
        if not score or duration < 2 or duration > 180:
            return None
        return {
            "video_id": post[2], "title": desc[:300], "author": post[1], "source_url": url,
            "likes": int(info.get("like_count") or 0), "views": int(info.get("view_count") or 0),
            "comments": int(info.get("comment_count") or 0), "shares": int(info.get("repost_count") or 0),
            "duration": duration, "cover": "", "hashtags": re.findall(r"#(\w+)", desc)[:20],
            "search_relevance": score, "discovery_source": source,
        }
    except (TypeError, ValueError):
        return None


def _verified_post(item):
    from yt_dlp import YoutubeDL
    query, url, source, store, refresh = item
    post = _POST.fullmatch(url)
    if not post:
        return None
    meta_path = store / (post[2] + ".post.json")
    if not refresh:
        for path in (meta_path, store.parent / "tk-note" / post[2] / "metadata.json"):
            try:
                if time.time() - path.stat().st_mtime < _TTL:
                    saved = _read(path)
                    if saved.get("source_url") == url:
                        return _post_data(query, url, "library" if source == "library" else "verified-cache", saved)
            except OSError:
                pass
    try:
        with YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True, "cachedir": False,
                        "socket_timeout": 7, "retries": 0, "extractor_retries": 0,
                        "logger": _QuietLogger(), "noplaylist": True}) as dl:
            info = dl.extract_info(url, download=False)
    except Exception:
        # A private/removed/unavailable result must never become a report.
        return None
    if not isinstance(info, dict) or str(info.get("id")) != post[2]:
        return None
    fields = ("id", "duration", "title", "description", "like_count", "view_count", "comment_count", "repost_count")
    safe = {k: info.get(k) for k in fields}
    safe["source_url"] = url
    meta_path.write_text(json.dumps(safe, ensure_ascii=False), encoding="utf8")
    return _post_data(query, url, source, safe)


class _QuietLogger:
    def debug(self, *args):
        pass

    info = warning = error = debug


def _read(path):
    try:
        data = json.loads(path.read_text(encoding="utf8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _links(values):
    return [v for v in values if isinstance(v, str) and _POST.fullmatch(v)][:8] if isinstance(values, list) else []


def _lookup(query, store, refresh):
    path = store / (hashlib.sha256(query.encode()).hexdigest() + ".json")
    cached = _read(path)
    urls = _links(cached.get("urls"))
    now = time.time()
    notice = ""
    source = "index-cache"
    if refresh or not urls or now - float(cached.get("time") or 0) > _TTL:
        try:
            fresh = _index(query)
            if fresh:
                urls = fresh
                source = "public-index"
                path.write_text(json.dumps({"time": now, "urls": urls}), encoding="utf8")
            elif urls:
                notice = "本次索引未返回新原帖，已复查上次收录。"
        except DiscoveryError as exc:
            notice = str(exc)
    return urls, source, notice


def discover(keyword, minimum, cache_dir, refresh=False):
    query = search_phrase(keyword)
    store = Path(cache_dir) / "public-index"
    store.mkdir(parents=True, exist_ok=True)
    for old in store.glob("*.json"):
        try:
            if time.time() - old.stat().st_mtime > 24 * 3600:
                old.unlink()
        except OSError:
            pass
    urls, source, notice = _lookup(query, store, refresh)
    # Optional operator-provided set of previously collected *public* links.
    library = _links(_read(Path(os.getenv("VIRALX_CACHE_DIR") or cache_dir) / "references.json").get(query))
    items = [(query, u, source, store, refresh) for u in urls]
    items.extend((query, u, "library", store, refresh) for u in library[:3] if u not in urls)
    alternatives = _SYNONYMS.get(query, ())
    # Re-score previously verified descriptions under equivalent terms without
    # sending another request or extending the lifetime of the cached evidence.
    if not refresh:
        for alt in alternatives:
            prior = _read(store / (hashlib.sha256(alt.encode()).hexdigest() + ".json"))
            if time.time() - float(prior.get("time") or 0) > _TTL:
                continue
            for u in _links(prior.get("urls")):
                meta = store / (u.rsplit("/", 1)[-1] + ".post.json")
                if u not in urls and meta.is_file() and time.time() - meta.stat().st_mtime < _TTL:
                    items.append((query, u, "index-cache", store, False))
    with ThreadPoolExecutor(max_workers=3) as pool:
        matches = {v["video_id"]: v for v in pool.map(_verified_post, items) if v}
        if alternatives and not notice and not matches:
            alt = alternatives[0]
            extra, extra_source, notice = _lookup(alt, store, refresh)
            seen = {item[1] for item in items}
            supplement = [(query, u, extra_source, store, refresh) for u in extra if u not in seen]
            items.extend(supplement)
            matches.update({v["video_id"]: v for v in pool.map(_verified_post, supplement) if v})
    if not items:
        raise DiscoveryError(notice or f"公开索引中没有找到「{query}」对应的 TikTok 原帖，请换一个具体品类。")
    eligible = [v for v in matches.values() if v["likes"] >= minimum]
    if not eligible:
        if matches:
            raise BelowMinimum(f"已核实 {len(matches)} 条相关原帖，均低于 {minimum:,} 赞。可单次放宽筛选，保留原设置。")
        raise DiscoveryError(notice or f"「{query}」没有可核实的相关短视频，可能是原帖受限或标题不匹配。")
    return eligible, query, notice
