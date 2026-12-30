import json
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/finalize/scripts"))
from resources import codex_catalog


class CodexCatalogTests(unittest.TestCase):
    def simulate(self, replies, times=None):
        process = MagicMock()
        with patch("resources.subprocess.Popen") as launch, patch("threading.Thread"), patch(
            "queue.Queue"
        ) as queue:
            launch.return_value.__enter__.return_value = process
            queue.return_value.get.side_effect = [json.dumps(reply) for reply in replies] + [None]
            try:
                if times is None:
                    return codex_catalog()
                with patch("time.monotonic", side_effect=times):
                    return codex_catalog()
            finally:
                process.kill.assert_called_once()

    def test_catalog_keeps_model_ids_from_successive_pages(self):
        self.assertEqual(self.simulate([
            {"id": 1, "result": {}},
            {"method": "catalog/progress"},
            {"id": 2, "result": {"data": [{"model": "first"}], "nextCursor": "page-two"}},
            {"id": 3, "result": {"data": [{"id": "second"}], "nextCursor": None}},
        ]), ["first", "second"])

    def test_catalog_rejects_a_repeated_cursor_across_multiple_pages(self):
        with self.assertRaisesRegex(ValueError, "Repeated model catalog cursor"):
            self.simulate([
                {"id": 1, "result": {}},
                {"id": 2, "result": {"data": [], "nextCursor": "a"}},
                {"id": 3, "result": {"data": [], "nextCursor": "b"}},
                {"id": 4, "result": {"data": [], "nextCursor": "a"}},
            ])

    def test_notifications_cannot_extend_the_deadline(self):
        with self.assertRaisesRegex(TimeoutError, "Model catalog lookup timed out"):
            self.simulate([
                {"method": "catalog/progress"},
                {"id": 1, "result": {}},
            ], times=[0, 11, 12, 13])


if __name__ == "__main__":
    unittest.main()
