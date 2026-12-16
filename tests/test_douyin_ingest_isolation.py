import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from viralx.video_ingest import GenericVideoDownloader, VideoAssetCollector


class DouyinIngestIsolationTests(unittest.TestCase):
    def _collector(self, root):
        return VideoAssetCollector(cache_dir=root)

    def test_candidates_get_independent_evidence_workspaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            collector = self._collector(tmp)
            media = {"https://cdn.example/one": b"one", "https://cdn.example/two": b"two"}

            def download(url, output):
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_bytes(media[url])
                return True

            with patch("viralx.video_ingest.douyin_discovery.download", side_effect=download):
                first = collector.prepare("https://www.douyin.com/video/111111111111111", "111111111111111",
                                          media_url="https://cdn.example/one")
                second = collector.prepare("https://www.douyin.com/video/222222222222222", "222222222222222",
                                           media_url="https://cdn.example/two")

            self.assertNotEqual(first.video_file, second.video_file)
            self.assertEqual(Path(first.video_file).parent.name, "111111111111111")
            self.assertEqual(Path(second.video_file).parent.name, "222222222222222")
            self.assertEqual(Path(first.video_file).read_bytes(), b"one")
            self.assertEqual(Path(second.video_file).read_bytes(), b"two")

    def test_legacy_generic_cache_is_copied_without_deleting_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            generic = GenericVideoDownloader(str(Path(tmp) / "generic"))
            legacy = generic.output_path("333333333333333")
            legacy.write_bytes(b"legacy")
            collector = self._collector(tmp)

            asset = collector.prepare("https://www.douyin.com/video/333333333333333", "333333333333333")

            self.assertEqual(asset.status, "reused")
            self.assertEqual(Path(asset.video_file).read_bytes(), b"legacy")
            self.assertTrue(legacy.is_file())
            self.assertNotEqual(Path(asset.video_file), legacy)


if __name__ == "__main__":
    unittest.main()
