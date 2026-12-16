import json
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from viralx import local_speech as asr, local_vision as vision, tutorial_plan as plan
from viralx.ai_analyzer import OpenAICompatibleAnalyzer, _primary_script
from viralx.evidence_contract import grounding_error
from viralx.shooting_plan import shot_timing


class SpeechTests(unittest.TestCase):
    def test_word_pause_and_low_confidence(self):
        def word(t, value):
            return SimpleNamespace(start=t, end=t+.3, word=value, probability=.95)
        s = SimpleNamespace(avg_logprob=-.2, no_speech_prob=.04, compression_ratio=1.1,
                            words=[word(1, "打开"), word(1.3, "文档"), word(7.1, "复制")])
        self.assertEqual([x[2] for x in asr._phrases([s])], ["打开文档", "复制"])
        s.no_speech_prob = .97
        self.assertFalse(list(asr._phrases([s])))

    def test_cache_matches_source_and_failure_is_not_usable_speech(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "source.mp4"
            video.touch()
            (root / "model.bin").touch()
            def run(cmd, **_):
                Path(cmd[-1]).write_text(json.dumps([[0, 2, "打开"], [-1, 0, "bad"],
                                                    [7, 99, "bad"], [9, 10.1, "结束"]]))
            with patch.object(asr, "runtime", return_value=(root/"python", root)), \
                    patch.object(asr.subprocess, "run", side_effect=run) as call:
                rows, state = asr.transcribe(video, 10, "a"*64)
                self.assertEqual(state, "completed")
                self.assertEqual(rows, [(0, 2, "打开"), (9, 10, "结束")])
                self.assertEqual(asr.transcribe(video, 10, "a"*64)[0], rows)
                self.assertEqual(call.call_count, 1)
                call.side_effect = subprocess.TimeoutExpired("asr", 1)
                self.assertEqual(asr.transcribe(video, 10, "b"*64), ([], "error"))
                self.assertEqual(asr.transcribe(video, 5000, "b"*64), ([], "unavailable"))
        with patch.dict(os.environ, VIRALX_LOCAL_ASR_DIR=""):
            self.assertIsNone(asr.runtime())


class ScreenTests(unittest.TestCase):
    def test_long_static_screencast_and_fast_edits(self):
        speech = [(i+.2, i+1.5, "输入文字") for i in range(0, 153, 3)]
        for cuts in ([], [1, 2, 2.2, 35, 118], [i/2 for i in range(1, 290)]):
            groups = plan.sections(153.73, speech, cuts)
            self.assertGreater(len(groups), 9)
            timeline = shot_timing(153.73, len(groups), [g[0] for g in groups])
            self.assertEqual(timeline[0][0], 0.)
            self.assertEqual(timeline[-1][1], 153.7)
            self.assertTrue(all(0 < b - a <= 12.6 for a, b in timeline))
            self.assertTrue(all(x[-1] == y[0] for x, y in zip(timeline, timeline[1:])))
            self.assertTrue(all(g[0] < p < g[-1] for p, g in zip(plan.sample_positions(groups, speech), groups)))
            self.assertEqual(sum(sum(g[0] <= t < g[-1] for g in groups) for t, _, _ in speech), len(speech))

    def test_only_independently_identified_outro_is_omitted(self):
        reader = SimpleNamespace(extract_frames=lambda *a, **kw: ["sample"], frame_times=[28.8])
        for kind, text, expected in [("platform", "抖音搜索 来抖音 发现更多创作者", 27),
                                     ("content", "抖音搜索教学", 30), ("platform", "抖音水印", 30)]:
            with patch.object(vision, "_generate", return_value={"text": text, "kind": kind}):
                self.assertEqual(vision._douyin_end(None, reader, "source", None, 30, [10, 27]), expected)
                self.assertEqual(vision._douyin_end(None, reader, "source", None, 30, [5, 13]), 30)

    def test_unrelated_product_and_title_alone_do_not_enable_tutorial(self):
        self.assertFalse(plan.screen_demo("视频制作软件教程", [], "软件"))
        self.assertFalse(plan.screen_demo("键盘", [(0, 1, "打开网页，进入输入框，点击菜单")], "键盘"))
        self.assertTrue(plan.screen_demo("表格助手", [(0, 3, "打开浏览器，点击菜单，粘贴到工作表")], "表格助手"))
        self.assertNotIn("实物", plan.silent_steps([("网页上有菜单", "")])[0]["shot"])

    def test_unrelated_screen_tool_uses_narration_and_keeps_true_pause(self):
        script = {"gist1": "选择工作表", "name1": "导入表格",
                  "line1": "先把这张工作表导入项目。", "shot1": "保留表格和菜单区域，点开工作表。",
                  "caption1": "导入工作表"}
        result = plan.write_steps(lambda *args: script, None, None, [[0,7],[7,14],[14,22]],
                                  {"frame1":"浏览器", "frame2":"页面加载中", "frame3":"表格"},
                                  [(1,3,"打开浏览器，导入工作表"), (15,19,"点击菜单，导入工作表")],
                                  "表格助手入门", "表格助手", "")
        self.assertIn("导入", result[0]["line"])
        self.assertEqual(result[1]["line"], "")
        self.assertFalse(result[1]["gist"])
        self.assertNotIn("PPT", str(result))

    def test_app_and_search_phrase_are_separate(self):
        step = plan._chat_demo("现在你只要在通讯录搜索示例，就可以添加为好友。", "好友列表", "示例")
        self.assertIn("打开通讯录", step["line"])
        self.assertNotIn("只要", step["line"])
        self.assertNotIn("立即", step["line"])

    def test_same_reference_facts_do_not_leak_into_another_product(self):
        example = dict(speech="点击下载", gist="原片下载文件", name="下载文件", line="一键下载",
                       caption="下载文件", shot="选择导出，下载文件。", different_tool=True)
        shot = plan.compose([example], [(0,7)], [("桌面", "")], "另一款应用", "不支持下载")[0]
        self.assertNotIn("下载", shot["line"] + shot["action"] + shot["caption"])
        self.assertNotIn("实物", shot["action"])
        self.assertTrue(plan._unsupported("全天候服务，消息秒回", "回复"))
        self.assertTrue(plan._unsupported("右下角弹窗", "聊天页面"))

    def test_script_tracks_both_applications_and_excludes_outro(self):
        data = {"platform":"douyin", "title":"文本助手+SlideApp 制作 PPT", "author":"示例作者",
                "evidence_bundle":{"visual_mode":"direct", "video_input":{"duration_seconds":35},
                                   "target_product":"文本助手", "tk_note_evidence":{"provider":"yt-dlp"}}}
        speech = [(0,4,"文本助手和 SlideApp 配合制作PPT"), (8,12,"打开浏览器进入主界面"),
                  (16,20,"复制PPT大纲"), (24,27,"打开 SlideApp 主页"), (33,34,"平台提示音")]
        def sample(reader, *args, sample_times, **kwargs):
            reader.frame_times = sample_times
            return ["s"] * len(sample_times)
        def observe(root, tmp, frames, cache):
            return {f"frame{i+1}":"文本助手和 SlideApp 界面" for i in range(len(frames))}
        with patch.object(asr, "transcribe", return_value=(speech, "completed")), \
             patch.object(vision, "_cuts", return_value=[8,16,24,32]), \
             patch.object(vision, "_douyin_end", return_value=32), \
             patch.object(vision, "_screen_observations", side_effect=observe), \
             patch.object(OpenAICompatibleAnalyzer, "extract_frames", sample):
            text = vision.LocalVision(".").analyze(data, "fake.mp4")
        self.assertEqual(grounding_error(text, data), "")
        script = _primary_script(text)
        self.assertIn("32 秒 · 4 镜", script)
        self.assertIn("复制大纲", script)
        self.assertIn("slideapp", script.casefold())
        self.assertNotIn("摆放", script)
        self.assertNotIn("留现场声", script)
        self.assertNotIn("平台提示音", data["evidence_bundle"]["tk_note_evidence"]["transcript"])
        self.assertIn("本机语音识别", script)
