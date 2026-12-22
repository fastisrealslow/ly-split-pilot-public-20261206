import unittest
from pathlib import Path
import tempfile
from media_check.finish import captions, run, stamp


class FinishTests(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual(stamp(59.9999), "00:01:00,000")
        self.assertEqual(
            captions([(0, 0.2, "甲"), (0.3, 0.5, "乙"), (1.2, 1.9, "丙")], 2).count(
                "-->"
            ),
            2,
        )
        for words in [
            [],
            [(0, 3, "bad")],
            [(0.4, 0.5, "a"), (0.1, 0.2, "b")],
            [(0, 0.1, "{markup}")],
        ]:
            with self.assertRaises(ValueError):
                captions(words, 2)

    def test_existing_zip_survives(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "review.zip"
            path.write_bytes(b"original")
            with self.assertRaises(FileExistsError):
                run(Path("missing"), path, 0, 1, Path(d))
            self.assertEqual(path.read_bytes(), b"original")

    def test_phrase_boundary(self):
        text = "一个比较理想的人生阶段是什么样子的？"
        words = [(i * 0.16, (i + 1) * 0.16, c) for i, c in enumerate(text)]
        rows = captions(words, 3.2).strip().split("\n\n")
        lines = [r.splitlines()[2] for r in rows]
        self.assertEqual("".join(lines), text)
        self.assertIn("什么样子的？", lines[-1])
        self.assertLessEqual(max(map(len, lines)), 15)
