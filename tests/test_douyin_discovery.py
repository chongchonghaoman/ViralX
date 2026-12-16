import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from viralx import douyin_discovery as dd
from viralx import web_app
from viralx.public_discovery import BelowMinimum, DiscoveryError


def _candidate(vid="123456789012345", title="腾讯推出元宝", relevance=10):
    return {
        "video_id": vid,
        "platform": "douyin",
        "title": title,
        "source_url": f"https://www.douyin.com/video/{vid}",
        "discovery_source": "douyin-index",
        "search_relevance": relevance,
    }


def _post(vid="123456789012345", title="腾讯推出元宝", likes=10000):
    return {**_candidate(vid, title), "author": "作者", "duration": 12.0,
            "likes": likes, "views": 100000, "comments": 3, "shares": 2,
            "_media_transport_url": "https://aweme.snssdk.com/aweme/v1/play/?a=1"}


class DouyinDiscoveryTests(unittest.TestCase):
    def test_index_uses_original_phrase_and_accepts_only_canonical_posts(self):
        query = "腾讯元宝"
        url = "https://www.douyin.com/video/123456789012345"
        rows = [{"url": url + "?refer=search", "title": "腾讯元宝教程"},
                {"url": url, "title": "腾讯元宝重复项"},
                {"url": url.replace(".com", ".com.example.org"), "title": query},
                {"url": url.replace("video", "shipin"), "title": query},
                {"url": url + "0", "title": "其他关键词"}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(dd, "index_results", return_value=rows) as index:
            with patch.object(dd, "_verify", return_value={}), self.assertRaises(dd.IndexOnly) as unavailable:
                dd.discover(query, 0, tmp)
            index.assert_called_once_with(query, "www.douyin.com/video", "抖音")
            self.assertEqual([c["source_url"] for c in unavailable.exception.candidates], [url])
            self.assertEqual(dd._lookup(query, Path(tmp) / "douyin-index", False), unavailable.exception.candidates)
            self.assertEqual(index.call_count, 1)
        self.assertEqual(web_app.public_discovery.search_phrase(query), "tencent yuanbao")

    def test_media_never_follows_an_untrusted_redirect(self):
        with patch.object(dd.requests, "get") as get:
            response = get.return_value.__enter__.return_value
            response.is_redirect = True
            response.headers = {"Location": "https://not-douyin.example/private"}
            self.assertFalse(dd._media("https://aweme.snssdk.com/aweme/v1/playwm/"))
            self.assertEqual(get.call_count, 1)
            self.assertIs(get.call_args.kwargs["allow_redirects"], False)

    def test_chinese_original_query_and_allowed_media_host(self):
        self.assertEqual(dd._match("腾讯推出元宝", "腾讯推出元宝 - 抖音"), 10)
        self.assertTrue(dd._media_allowed("https://aweme.snssdk.com/aweme/v1/play/?a=1"))
        self.assertTrue(dd._media_allowed("https://v3.douyincdn.com/video/t.mp4"))
        self.assertFalse(dd._media_allowed("http://v3.douyincdn.com/video/t.mp4"))
        self.assertFalse(dd._media_allowed("https://evil.example/video.mp4"))

    def test_parse_rejects_bad_id_non_original_and_invalid_duration(self):
        def html(item):
            data = {"loaderData": {"video_(id)/page": {"videoInfoRes": {"item_list": [item]}}}}
            return "window._ROUTER_DATA = " + json.dumps(data)

        base = {"aweme_id": "123456789012345", "desc": "腾讯推出元宝",
                "author": {"nickname": "作者"}, "statistics": {},
                "video": {"duration": 12000, "play_addr": {"url_list": [
                    "https://aweme.snssdk.com/aweme/v1/play/?a=1"]}}}
        self.assertIsNone(dd._parse_post(html(base), "999999999999999"))
        image = {**base, "images": [{"url_list": ["https://img.example/a.jpg"]}]}
        self.assertIsNone(dd._parse_post(html(image), base["aweme_id"]))
        short = {**base, "video": {**base["video"], "duration": 1000}}
        self.assertIsNone(dd._parse_post(html(short), base["aweme_id"]))

    def test_discover_hides_temporary_media_url_from_web_payload(self):
        with patch.object(web_app.public_discovery, "enabled", return_value=True), \
             patch.object(web_app.douyin_discovery, "discover", return_value=([_post()], "腾讯推出元宝", "")), \
             patch.object(web_app, "_local_model", return_value=True), \
             patch.object(web_app, "_create_ai_analyzer") as make_ai, \
             patch.object(web_app, "_checkpoint_store") as make_store:
            make_ai.return_value.batch_analyze_streaming.return_value = []
            make_store.return_value = Mock()
            with web_app.app.test_request_context("/api/analyze", method="POST",
                                                  json={"keyword": "腾讯推出元宝", "platform": "douyin"}):
                lines = list(web_app.build_analyze_response({"min_likes": 0, "video_cache_dir": "x"}, 1).response)
        body = "".join(lines)
        self.assertNotIn("_media_transport_url", body)
        self.assertNotIn("aweme.snssdk.com", body)

    def test_no_results_and_minimum_and_index_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(dd, "index_results", return_value=[]):
                with self.assertRaises(DiscoveryError):
                    dd.discover("腾讯推出元宝", 0, tmp)
            with patch.object(dd, "_lookup", return_value=[_candidate()]), \
                 patch.object(dd, "_verify", return_value={_candidate()["video_id"]: {"title": "腾讯推出元宝", "likes": 1}}):
                with self.assertRaises(BelowMinimum):
                    dd.discover("腾讯推出元宝", 100, tmp)

    def test_health_reports_both_keyword_platforms(self):
        cfg = {"analysis_mode": "pipeline", "model_provider": "openai", "rapidapi_key": "key",
               "model_api_key": "", "model_config_error": "", "shot_engine": "skip",
               "model_supports_vision": False}
        with patch.object(web_app.public_discovery, "enabled", return_value=True), \
             patch.object(web_app, "_local_model", return_value=False), \
             patch.object(web_app, "model_is_ready", return_value=False), \
             patch.object(web_app, "normalize_shot_config", return_value={"engine": "skip"}), \
             patch.object(web_app, "ShotLoomCoreAnalyzer") as shot, \
             patch.object(web_app.libtv_auth, "status", return_value={"state": "disconnected", "connected": False, "cli_installed": False}):
            shot.return_value.status.return_value = {"ready": False}
            payload = web_app.build_health_payload(cfg, "local")
        self.assertEqual(payload["keyword_search_platforms"], ["douyin", "tiktok"])

    def test_douyin_keyword_does_not_call_tiktok_even_with_key(self):
        with patch.object(web_app.public_discovery, "enabled", return_value=True), \
             patch.object(web_app.douyin_discovery, "discover", return_value=([_post()], "q", "")) as douyin, \
             patch.object(web_app, "TikTokViralAnalyzer") as tiktok, \
             patch.object(web_app, "_local_model", return_value=True), \
             patch.object(web_app, "_create_ai_analyzer") as make_ai, \
             patch.object(web_app, "_checkpoint_store") as make_store:
            make_ai.return_value.batch_analyze_streaming.return_value = []
            make_store.return_value = Mock()
            cfg = {"rapidapi_key": "secret", "min_likes": 0, "video_cache_dir": "x"}
            with web_app.app.test_request_context("/api/analyze", method="POST", json={"keyword": "q", "platform": "douyin"}):
                list(web_app.build_analyze_response(cfg, 1).response)
        douyin.assert_called_once()
        tiktok.assert_not_called()

    def test_tiktok_old_request_and_direct_link_skip_discovery(self):
        with patch.object(web_app.public_discovery, "enabled", return_value=False), \
             patch.object(web_app, "TikTokViralAnalyzer") as analyzer, \
             patch.object(web_app, "_local_model", return_value=True), \
             patch.object(web_app, "_create_ai_analyzer") as make_ai, \
             patch.object(web_app, "_checkpoint_store") as make_store:
            instance = analyzer.return_value
            instance.search_viral_videos.return_value = [{"video_id": "1", "source_url": "https://www.tiktok.com/@a/video/1", "title": "x"}]
            instance.extract_video_info.return_value = _candidate("1", "x")
            make_ai.return_value.batch_analyze_streaming.return_value = []
            make_store.return_value = Mock()
            cfg = {"rapidapi_key": "secret", "min_likes": 0, "output_dir": "x", "video_cache_dir": "x"}
            with web_app.app.test_request_context("/api/analyze", method="POST", json={"keyword": "q"}):
                list(web_app.build_analyze_response(cfg, 1).response)
            self.assertTrue(instance.search_viral_videos.called)

        with patch.object(web_app.douyin_discovery, "discover") as douyin, patch.object(web_app, "TikTokViralAnalyzer") as tiktok:
            with web_app.app.test_request_context("/api/analyze", method="POST", json={"keyword": "https://www.douyin.com/video/123", "platform": "tiktok"}):
                response = list(web_app.build_analyze_response({"min_likes": 0}, 1).response)
            douyin.assert_not_called()
            tiktok.assert_not_called()
            self.assertIn("跳过关键词搜索", "".join(response))
            self.assertEqual(web_app.direct_video_data("https://www.douyin.com/video/123")["platform"], "douyin")


if __name__ == "__main__":
    unittest.main()
