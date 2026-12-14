import json
import os
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch
from yt_dlp import YoutubeDL

from viralx import local_vision, public_discovery as search, shooting_plan, web_app, worker_server
from viralx.ai_analyzer import AIAnalyzer, OpenAICompatibleAnalyzer, _primary_script
from viralx.video_ingest import VideoIngestError
from viralx.evidence_contract import grounding_error

VIDEO_ID = "7234567890123456789"
URL = f"https://www.tiktok.com/@test/video/{VIDEO_ID}"
POST = {"id": VIDEO_ID, "description": "Coffee grinder for home", "duration": 15,
        "like_count": 7312, "view_count": 80000, "url": "https://cdn.invalid/private"}


class DiscoveryTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, VIRALX_PUBLIC_DISCOVERY="1", VIRALX_CACHE_DIR=tmp.name,
                         VIRALX_LOCAL_VISION_DIR=tmp.name, VIRALX_RUNTIME="worker")
        env.start()
        self.addCleanup(env.stop)

    def test_only_canonical_tiktok_posts(self):
        junk = [URL + "/extra", "https://www.tiktok.com.evil/@test/video/" + VIDEO_ID,
                "https://shop.tiktok.com/example", "https://www.tiktok.com/@test", "http://localhost/"]
        links = search.index_links("coffee", [{"url": x} for x in [*junk, URL + "?tracking=1", URL]])
        self.assertEqual(links, [URL])
        self.assertEqual(search.search_phrase(" 照画灯 "), "picture lights")
        self.assertEqual(search._score("picture lights", "glowing art light paintings"), 0)
        self.assertEqual(search._score("coffee grinder", "coffee mug"), 0)
        self.assertIsNone(search._post_data("coffee grinder", URL, "public-index", {**POST, "id": "42"}))

    def test_keyboard_category_and_model_do_not_require_literal_axis(self):
        for phrase in ("磁轴键盘", "磁轴 键盘", "霍尔效应键盘", "magnetic axis keyboard",
                       "magnetic switch keyboard", "Hall-effect keyboards"):
            with self.subTest(phrase=phrase):
                self.assertEqual(search.search_phrase(phrase), "hall effect keyboard")
        for title in ("Gaming keyboard with ROG HFX magnetic switches", "Modding the Wooting 80HE",
                      "My first #halleffect #keyboard", "AULA WIN68 HE #magneticswitches #keyboard"):
            self.assertGreater(search._score("hall effect keyboard", title), 0)
        for title in ("Keyboard with magnetic top frames", "Hall effect controller review",
                      "Magnetic gaming keyboard cover", "mechanical keyboard and mouse"):
            self.assertEqual(search._score("hall effect keyboard", title), 0)

    def test_keyboard_uses_alternate_terminology_when_first_search_is_empty(self):
        info = {**POST, "description": "Magnetic switches on this gaming keyboard"}
        with patch.object(search, "_index", side_effect=[[], [URL]]) as index, \
                patch.object(YoutubeDL, "extract_info", return_value=info):
            rows, _, _ = search.discover("磁轴键盘", 5000, self.root)
            self.assertEqual(rows[0]["video_id"], VIDEO_ID)
            self.assertEqual([item.args[0] for item in index.call_args_list],
                             ["hall effect keyboard", "magnetic switch keyboard"])

    def test_sse_index_filters_and_uses_domain(self):
        content = json.dumps({"results": [{"url": URL, "text": "coffee grinder"}]})
        event = {"result": {"content": [{"type": "text", "text": content}]}}
        with patch.object(search.requests, "post") as post:
            post.return_value.content = ("event: message\ndata: " + json.dumps(event)).encode()
            self.assertEqual(search._index("coffee grinder"), [URL])
            args = post.call_args.kwargs["json"]["params"]["arguments"]
            self.assertEqual(args["includeDomains"], ["www.tiktok.com"])
            self.assertEqual(args["query"], "coffee grinder")
            post.return_value.status_code = 429
            with self.assertRaisesRegex(search.DiscoveryError, "频率"):
                search._index("coffee grinder")

    def test_verify_before_ranking_and_respect_refresh(self):
        with patch.object(search, "_index", return_value=[URL]) as index, \
                patch.object(YoutubeDL, "extract_info", return_value=POST) as post:
            rows, query, _ = search.discover("咖啡磨豆机", 5000, self.root)
            self.assertEqual(rows[0]["discovery_source"], "public-index")
            self.assertEqual(query, "coffee grinder")
            self.assertNotIn("cdn.invalid", json.dumps(rows))
            with self.assertRaises(search.BelowMinimum):
                search.discover(query, 10000, self.root)
            cached = search.discover(query, 0, self.root)[0]
            self.assertEqual(cached[0]["discovery_source"], "verified-cache")
            self.assertEqual(post.call_count, 1)
            self.assertEqual(index.call_count, 1)
            search.discover(query, 0, self.root, refresh=True)
            self.assertEqual(post.call_count, 2)
            self.assertEqual(index.call_count, 2)
            self.assertNotIn("cdn.invalid", (self.root / "public-index" / (VIDEO_ID + ".post.json")).read_text())

    def test_unavailable_index_rechecks_only_matching_history(self):
        (self.root / "references.json").write_text(json.dumps({"coffee grinder": [URL]}))
        with patch.object(search, "_index", side_effect=search.DiscoveryError("限流")), \
                patch.object(YoutubeDL, "extract_info", return_value=POST):
            rows, _, notice = search.discover("coffee grinder", 5000, self.root)
            self.assertEqual(rows[0]["discovery_source"], "library")
            self.assertEqual(notice, "限流")
            with self.assertRaisesRegex(search.DiscoveryError, "限流"):
                search.discover("garden lights", 0, self.root)

    def test_health_does_not_claim_a_missing_model(self):
        config = {**web_app.DEFAULT_CONFIG, "model_api_key": "", "rapidapi_key": "", "shot_engine": "direct"}
        self.assertFalse(web_app.build_health_payload(config)["configured"]["model"])
        for name in ("llama-cli.exe", "llama-mtmd-cli.exe", "model.gguf", "mmproj.gguf"):
            (self.root / name).touch()
        payload = web_app.build_health_payload(config)
        self.assertTrue(payload["analysis_ready"])
        self.assertEqual(payload["analysis_provider"], "local-qwen")
        self.assertEqual(payload["keyword_search_provider"], "public-index")
        self.assertNotIn(str(self.root), str(payload))
        config["rapidapi_key"] = "private"
        self.assertEqual(web_app.build_health_payload(config)["keyword_search_provider"], "rapidapi-multisource")

    def test_public_api_shortlist_precedes_report_and_omits_private_paths(self):
        data = search._post_data("coffee grinder", URL, "public-index", POST)
        data["tk_note_task_log"] = "private-location"
        config = {**web_app.DEFAULT_CONFIG, "rapidapi_key": "", "video_cache_dir": str(self.root)}
        with patch.object(web_app, "load_config", return_value=config), \
                patch.object(search, "discover", return_value=([data], "coffee grinder", "")) as find, \
                patch.object(web_app, "_create_ai_analyzer") as ai:
            ai.return_value.batch_analyze_streaming.return_value = [
                {**data, "pipeline_status": "completed", "evidence_bundle_path": "private-location"}]
            app = worker_server.create_worker_app()
            response = app.test_client().post("/api/analyze", json={
                "keyword": "咖啡磨豆机", "product_info": "private-brief", "include_below_minimum": True,
            })
            raw = response.get_data(as_text=True)
            parts = [json.loads(line) for line in raw.splitlines()]
            self.assertEqual(find.call_args.args[1], 0)
            self.assertNotIn("private-brief", str(find.call_args))
            self.assertNotIn("private-location", raw)
            self.assertEqual(parts[1]["candidates"][0]["source_url"], URL)
            self.assertEqual(parts[-1]["failed_videos"], 0)

    def test_reference_retries_once_but_respects_denials(self):
        with patch("viralx.ai_analyzer.time.sleep") as wait:
            ai = AIAnalyzer(shot_engine="skip", video_cache_dir=str(self.root))
            data = {"video_id": VIDEO_ID, "discovery_source": "public-index"}
            for reason, expected in (("DownloadError", 2), ("DownloadError HTTP 403", 1),
                                     ("DownloadError HTTP 429", 1), ("身份不一致", 1)):
                with patch.object(ai.video_collector, "prepare", side_effect=VideoIngestError(reason)) as prepare:
                    result = ai.analyze_video_script_details(data, URL)
                    self.assertEqual(prepare.call_count, expected)
                    self.assertEqual(result["pipeline_stage"], "collection")
            wait.assert_called_once_with(2)

    def test_brief_is_not_amplified_into_unsupported_claims(self):
        script = {k: "近景拿起杯子" for k in shooting_plan.script_keys(3)}
        script["line2"] = "一甩全清，不沾不堵"
        script["shot2"] = "倒扣，粉屑自动滑落"
        brief = "可拆卸接粉杯，清洁方便。突出早晨。"
        checked = shooting_plan._filming_plan("磨豆机", local_vision._selling_point(brief),
                                               script, [("杯子", "截图")] * 3, shooting_plan.shot_timing(15, 3))
        self.assertNotIn("一甩全清", checked[1]["line"])
        self.assertNotIn("自动滑落", checked[1]["action"])
        self.assertEqual(local_vision._selling_point("有线供电，暖白光。不得宣传无线、免打孔。"), "有线供电，暖白光")
        self.assertEqual(local_vision._selling_point("禁止写成可充电，不能承诺免打孔"), "")

    def test_not_visible_state_survives_text_cleanup(self):
        answer = {key: "正常文案" for key in shooting_plan.script_keys(3)}
        answer["match"] = "not_visible"
        with patch.object(local_vision.subprocess, "run") as run:
            run.return_value.stdout = json.dumps(answer).encode()
            result = local_vision._generate(self.root, self.root, "brief", shooting_plan.script_keys(3))
            self.assertEqual(result["match"], "not_visible")

    def test_two_pass_report_keeps_product_claims_out_of_observations(self):
        video = {"title": "coffee grinder", "evidence_bundle": {"visual_mode": "direct",
                 "video_input": {"duration_seconds": 12}, "target_product": "磨豆机", "product_info": "拆洗方便"}}
        observations = {k: "机器旁有一个杯子" for k in shooting_plan.observation_keys(3)}
        script = {**{k: "近景手持杯子" for k in shooting_plan.script_keys(3)}, "match": "visible"}
        def sample(reader, *args, **kwargs):
            reader.frame_times = [0, 4.151, 8.332]
            return ["a", "b", "c"]
        with patch.object(OpenAICompatibleAnalyzer, "extract_frames", sample), \
                patch.object(local_vision, "_generate", side_effect=[observations, script]) as generate:
            text = local_vision.LocalVision(self.root).analyze(video, "fake.mp4")
        self.assertNotIn("拆洗方便", generate.call_args_list[0].args[2])
        self.assertIn("拆洗方便", generate.call_args_list[1].args[2])
        self.assertEqual(grounding_error(text, video), "")
        self.assertIn("[VIDEO:00:04.151-", text)
        self.assertIn("口播", _primary_script(text))
        self.assertEqual(video["evidence_bundle"]["video_input"]["frame_count"], 3)

    def test_director_plan_preserves_timeline_and_separates_references(self):
        self.assertEqual(local_vision._still_description("手持键盘，镜头快速移动。"), "手持键盘。")
        for duration, count in [(1.8, 3), (12, 9), (15, 9), (28.4, 8), (62.4958, 9), (68.45, 9)]:
            schedule = shooting_plan.shot_timing(duration, count)
            self.assertEqual((schedule[0][0], schedule[-1][1]), (0, round(duration * 10) / 10))
            self.assertTrue(all(b > a for a, b in schedule))
            self.assertEqual([s[1] for s in schedule[:-1]], [s[0] for s in schedule[1:]])

    def test_same_product_follows_each_source_and_preserves_original_order(self):
        result = {k: "磁吸键帽自动弹出" for k in shooting_plan.script_keys(9)}
        for cue, name in [("手持键盘包装盒，背景为显示器", "包装入画"), ("男子坐在电竞椅上", "人物入画")]:
            frames = [cue] + ["双手打字，背景为显示器"] * 7 + ["黑屏"]
            source = [(text, f"[VIDEO:00:0{i}.000-00:0{i}.080]") for i, text in enumerate(frames)]
            text = shooting_plan.render_script("磁轴键盘", "", "", result, source, 62.5, "可见")
            body, options = text.split("### 可选优化")
            self.assertIn(f"#### 镜 01 · 0–6.9 秒 · {name}", body)
            self.assertIn("#### 镜 09 · 55.6–62.5 秒 · 黑场", body)
            self.assertIn("**原片参考** " + cue, body)
            for forbidden in ("磁吸", "最强", "答案是", "猜", "盲听", "换向", "15 秒精剪版", "备选开场"):
                self.assertNotIn(forbidden, text)
            for label in ("#### 镜 ", "**原片参考**", "**机位与动作**", "**口播**", "**声音**",
                          "**屏幕字幕**", "**剪辑要点**", "[VIDEO:"):
                self.assertEqual(body.count(label), 9, label)
            self.assertLessEqual(options.count("> **镜"), 2)
            self.assertIn("> **镜", options)
            self.assertNotIn("**屏幕字幕**", options)
            self.assertNotIn("试录两秒", body)

    def test_reference_groups_preserve_first_last_and_internal_cut_points(self):
        starts = [0, .7, 1.2, 2, 3, 3.5, 5.6, 6, 6.9, 7.8, 10.2, 12, 14]
        groups = shooting_plan.reference_groups(20, starts)
        self.assertEqual(len(groups), 9)
        self.assertEqual(groups[0], [0, .7])
        self.assertEqual(groups[-1], [14, 20])
        self.assertEqual([t for group in groups for t in group[:-1]], starts)
        self.assertEqual(shooting_plan.reference_groups(10, [0, 11]), [])
        timing = shooting_plan.shot_timing(20, len(groups), [g[0] for g in groups])
        self.assertEqual(timing[0], (0, .7))
        self.assertEqual(timing[-1], (14, 20))
        self.assertEqual(shooting_plan.shot_timing(12, 3, [0, 1.18, 9.1]),
                         [(0, 1.2), (1.2, 9.1), (9.1, 12)])

    def test_timed_speech_is_scoped_to_its_shot_and_unverified_claims_are_not_transferred(self):
        data = [{"start": 4.2, "end": 6, "text": "Brand Pro X"},
                {"start": .1, "end": 1.9, "text": "How are they strafing?"},
                {"start": 8, "end": 9, "text": "[Music]"},
                {"start": 15, "end": 30, "text": "out of range"}, {"bad": 123}]
        (self.root / "segments.json").write_text(json.dumps(data), encoding="utf-8")
        self.assertFalse(local_vision._timed_speech(self.root / "other.mp4", 12))
        speech = local_vision._timed_speech(self.root / "source.mp4", 12)
        timing = shooting_plan.shot_timing(12, 3)
        result = {k: "Brand Pro X 拥有快速触发" for k in shooting_plan.script_keys(3, True)}
        result["transcript"] = local_vision._dialogue_by_group(timing, speech)
        self.assertEqual(result["transcript"], ["How are they strafing?", "Brand Pro X", ""])
        result["line3"] = "继续看这双手。"
        source = [("手在键盘上", "截图")] * 3
        shots = shooting_plan._filming_plan("磁轴键盘", "", result, source, timing)
        self.assertIn("换向", shots[0]["line"])
        self.assertNotIn("换向", shots[1]["line"])
        self.assertEqual(shots[2]["line"], "")
        for shot in shots:
            for key in ("name", "line", "action", "caption", "sound"):
                self.assertNotIn("Brand", shot[key])
                self.assertNotIn("快速触发", shot[key])

    def test_key_sequence_comes_from_actual_subtitles_including_reversed_order(self):
        focus = shooting_plan._spoken_focus
        self.assertIsNone(focus("pressing A", "手在键盘上", "磁轴键盘"))
        self.assertIsNone(focus("pressing D then switch to pressing A", "纸盒", "照画灯"))
        for a, b in (("D", "A"), ("A", "D"), ("Q", "E")):
            chosen = focus(f"switch to pressing {b}", "手在键盘上", "磁轴键盘", f"pressing {a}")
            self.assertEqual(chosen[2], f"从 {a} 换到 {b}")

    def test_product_attributes_and_testimonials_do_not_leak_into_adjacent_props(self):
        result = {key: "近景，人物举起键盘，背景保留显示器和桌面的位置。" for key in shooting_plan.script_keys(3)}
        result.update(line1="它能更优，我先换掉塑料外壳。", line2="随身携带更方便。",
                      shot2="中景，演员靠墙握键盘。切回手持磁轴鼠标，背景电竞桌与显示器保持一致。",
                      line3="我把键盘放在桌上。")
        source = [("手持键盘侧边", "图"), ("手握鼠标", "图"), ("键盘在桌面上", "图")]
        shots = shooting_plan._filming_plan("磁轴键盘", "磁轴键盘", result, source, shooting_plan.shot_timing(18, 3))
        self.assertNotIn("磁轴鼠标", shots[1]["action"])
        self.assertEqual([s["line"] for s in shots], ["", "", "我把键盘放在桌上。"])

    def test_unrelated_video_only_lends_its_composition(self):
        result = {k: "示范原片中的搅拌动作" for k in shooting_plan.script_keys(3)}
        result["match"] = "not_visible"
        source = [("搅拌器近景", "截图")] * 3
        shots = shooting_plan._filming_plan("桌灯", "", result, source, shooting_plan.shot_timing(12, 3))
        self.assertTrue(all("桌灯" in item["action"] and "搅拌" not in item["action"] for item in shots))

    def test_unknown_control_is_only_in_the_observation(self):
        result = {key: "轻按无线遥控按钮" for key in shooting_plan.script_keys(3)}
        source = [("双手持灯体", "截图"), ("手持遥控器，背景是沙发", "截图"), ("墙上的画", "截图")]
        text = shooting_plan.render_script("照画灯", "有线供电，暖白光", "有线供电，暖白光",
                                           result, source, 12, "仅参考拍法")
        self.assertIn("**原片参考** 手持遥控器", text)
        self.assertEqual(text.count("遥控"), 1)
        self.assertIn("空手指向产品", text)
        self.assertIn("有线供电，暖白光", text)
        self.assertNotIn("15 秒精剪版", text)

    def test_long_prompt_echo_cannot_be_mistaken_for_the_response(self):
        answer = {key: "正常文案" for key in shooting_plan.script_keys(3)}
        answer["match"] = "visible"
        with patch.object(local_vision.subprocess, "run") as run:
            run.return_value.stdout = ('> {"素材": "not closed ... (truncated)\n' + json.dumps(answer)).encode()
            self.assertEqual(local_vision._generate(self.root, self.root, "brief", tuple(answer)), answer)
