"""Regression tests for literal dividers and adjacent prose."""
import unittest

from translate_worker import validate


class SeparatorValidation(unittest.TestCase):
    def verify(self, source, target, number=1):
        return validate(
            {"title_zh": "标题", "author_zh": "", "review_note": "已核",
             "paragraphs": [{"n": number, "zh": target}]},
            [source], [0], "")

    def test_760_divider_is_literal(self):
        line = " ".join(["*"] * 34)
        self.assertEqual(self.verify(line, line)["paragraphs"][0]["zh"], line)
        for invalid in ("", "* * *", line[2:], "分隔线", " ".join(["~"] * 34)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.verify(line, invalid)
        with self.assertRaises(ValueError):
            self.verify(line, line, 2)

    def test_prose_with_symbols_is_still_validated(self):
        source = "* " * 20 + "Remember this day."
        with self.assertRaises(ValueError):
            self.verify(source, source)
        with self.assertRaises(ValueError):
            self.verify("Write to author@example.org", "请来信。")
        with self.assertRaises(ValueError):
            self.verify("Keep praying. " * 30, "祷告")


if __name__ == "__main__":
    unittest.main()
