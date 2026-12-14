"""Offline coverage of the BYOK video contract and recovery invariants."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from viralx import openai_video
from viralx.ai_analyzer import OpenAICompatibleAnalyzer, _primary_script
from viralx.checkpoint_store import CheckpointStore
from viralx.evidence_contract import final_video_prompt, final_evidence_prompt, grounding_error, source_filename
from viralx.worker_server import create_worker_app


def response(body, status=200):
    result = requests.Response()
    result.status_code = status
    result._content = json.dumps(body).encode()
    return result


class PipelineRegressions(unittest.TestCase):
    def setUp(self):
        self.data = {"evidence_bundle": {
            "target_product": "照画灯", "product_info": "仅支持有线供电，禁止宣传充电。",
            "visual_mode": "direct", "video_input": {"duration_seconds": 5.6},
            "platform_evidence": {"duration": 6},
        }}
        self.report = ("照画灯 [TARGET:product] [TARGET:visible]\n标题 [META:title]\n"
                       "评论未采集 [META:comments]\n开场 [VIDEO:00:00-00:01]\n结尾 [VIDEO:00:03-00:05.600]")

    def test_each_prompt_has_brief_and_actual_duration(self):
        for build in (final_video_prompt, final_evidence_prompt):
            prompt = build(self.data)
            self.assertIn("仅支持有线供电，禁止宣传充电。", prompt)
            self.assertIn("5.6 秒", prompt)

    def test_script_uses_only_execution_section(self):
        report = "## 一页结论\nother\n## 高保真复刻执行脚本\n### 逐镜执行表\n镜头一\n## 证据索引\nother"
        self.assertEqual(_primary_script(report), "### 逐镜执行表\n镜头一")

    def test_bad_extra_citation_fails_even_if_minimum_good_citations_present(self):
        self.assertEqual(grounding_error(self.report, self.data), "")
        for ref in ("[VIDEO:00:00-00:05.601]", "[VIDEO:00:42-00:44]", "[VIDEO:00:01-00:00]",
                    "[VIDEO:00:01-00:01]", "[SHOT:S998]"):
            self.assertTrue(grounding_error(self.report + ref, self.data), ref)

    def test_sparse_shot_ids_take_precedence_over_count(self):
        self.data["evidence_bundle"].update(visual_mode="professional", shot_evidence={
            "shot_count": 2, "shots": [{"shot_id": "S001"}, {"shot_id": "S004"}],
        })
        self.assertEqual(grounding_error(self.report + "[SHOT:S001][SHOT:S004]", self.data), "")
        self.assertTrue(grounding_error(self.report + "[SHOT:S001][SHOT:S002]", self.data))

    def test_checkpoint_only_trusts_local_verified_basenames(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "12345.mp4"
            source.write_bytes(b"media")
            video = {"file_name":source.name, "source_sha256":hashlib.sha256(b"media").hexdigest()}
            bundle = {"video_input":video}
            audit = root / "viralx-evidence" / "evidence-bundle.json"
            audit.parent.mkdir()
            audit.write_text(json.dumps(bundle), encoding="utf-8")
            snapshot = CheckpointStore(root / "cache")._snapshot_internal_artifacts(
                "a" * 32, {"evidence_bundle_path": str(audit)})
            self.assertEqual(snapshot["source_video_path"], str(source))
            for name in ("../12345.mp4", "a\\b.mp4", "c:123.mp4", "123.txt"):
                video["file_name"] = name
                with self.assertRaises(ValueError):
                    source_filename(bundle)

    def test_routing_error_does_not_submit_images(self):
        client = OpenAICompatibleAnalyzer(api_key="stub", model="unavailable", base_url="https://example.invalid")
        with patch("requests.post", return_value=response({"error":"model_not_found"},404)) as post:
            result = client.analyze(self.data, __file__)
        self.assertIn("404", result)
        self.assertEqual(post.call_count, 1)

    def test_media_specific_fallback_retains_both_attempts(self):
        client = OpenAICompatibleAnalyzer(api_key="stub", model="demo", base_url="https://example.invalid")
        client.request_gap_seconds = 0
        client.frame_times = [.125]
        with patch.object(client, "extract_frames", return_value=[__file__]), patch("requests.post", side_effect=[
            response({"error":"unsupported video_url"},400), response({"choices":[{"message":{"content":"ok"}}]})
        ]):
            self.assertEqual(client.analyze(self.data, __file__), "ok")
        attempts = self.data["evidence_bundle"]["video_input"]["transport_attempts"]
        self.assertEqual([a["status_code"] for a in attempts], [400, 200])

    def test_astra_upload_response_and_cleanup(self):
        self.assertFalse(openai_video.supports_video("https://example.invalid/v1", "gpt-6.3-astra"))
        self.assertFalse(openai_video.supports_video(openai_video.ROOT, "gpt-4.1-mini"))
        client = OpenAICompatibleAnalyzer(api_key="stub", model="gpt-6.3-astra", base_url=openai_video.ROOT)
        reply = {"output":[{"type":"video_read_call"}, {"type":"message","content":[
            {"type":"output_text","text":self.report}
        ]}]}
        with patch("requests.post", side_effect=[response({"id":"file-abc"}),response(reply)]) as post, \
             patch("requests.delete", return_value=response({"deleted":True})) as remove:
            self.assertEqual(client.analyze(self.data, __file__), self.report)
        self.assertEqual(post.call_args_list[0].kwargs["data"], {"purpose":"user_data"})
        payload = post.call_args_list[1].kwargs["json"]
        self.assertFalse(payload["store"])
        self.assertEqual(payload["tools"], [{"type":"video_read","execution":"server"}])
        self.assertEqual(payload["input"][0]["content"][0]["file_id"], "file-abc")
        self.assertEqual(remove.call_args.args[0], openai_video.ROOT + "/files/file-abc")
        self.assertEqual(self.data["evidence_bundle"]["video_input"]["remote_file_cleanup"], "deleted")

    def test_astra_failure_still_attempts_cleanup(self):
        audit = {}
        with patch("requests.post", side_effect=[response({"id":"file-abc"}), response({}, 429)]), \
             patch("requests.delete", side_effect=requests.Timeout("secret")) as remove:
            result = openai_video.analyze(Path(__file__), "prompt", "stub", "gpt-6.3-astra", audit)
        self.assertIn("429", result)
        self.assertNotIn("secret", result)
        self.assertEqual(audit["remote_file_cleanup"], "unconfirmed")
        remove.assert_called_once()

    def test_public_worker_requires_own_key_for_provider_change_and_restricts_link_sources(self):
        client = create_worker_app().test_client()
        for path in ("/api/analyze", "/api/jobs"):
            self.assertEqual(client.post(path, json={"keyword":"https://example.com/video"}).status_code, 400)
            self.assertEqual(client.post(path, json={"keyword":"lamp"}, headers={
                "X-ViralX-Model-Provider": "custom", "X-ViralX-Model-Base-URL":"https://example.com/v1",
            }).status_code, 400)
