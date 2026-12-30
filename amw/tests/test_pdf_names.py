import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pdf_names import pdf_filename


class PdfNames(unittest.TestCase):
    def test_same_names_as_click_and_save(self):
        # The same file is in the tests of the browser extension Click & Save.
        examples = json.loads(Path(__file__).with_name("noms-communs.json").read_text(encoding="utf-8"))
        for example in examples:
            with self.subTest(example["nom"][:40]):
                self.assertEqual(pdf_filename(example["auteurs"], example["titre"], example["arxiv"]), example["nom"])


if __name__ == "__main__":
    unittest.main()
