"""Write's Word documents (desktop/wordfile.py): what goes into a .docx comes back out of it."""
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "desktop"))
import wordfile as wf  # noqa: E402


def essay():
    doc = wf.blank()
    doc["page"], doc["margins"] = "a4", [1, 1.25, 1, 1.25]
    doc["paragraphs"] = [
        wf.paragraph("Why we write", "title", align="center"),
        wf.paragraph("Beginnings", "h1"),
        {**wf.paragraph(), "runs": [{"text": "I write to "}, {"text": "find out", "b": True, "color": "#e8772a"},
                                    {"text": " what I think.\tAnd <this> & that", "i": True, "hl": "#fff2a8", "size": 14.0}]},
        wf.paragraph("one", list="bullet"), wf.paragraph("nested", list="bullet", indent=1),
        wf.paragraph("first", list="number"), wf.paragraph("second", list="number"),
        wf.paragraph("between"),
        wf.paragraph("first again", list="number"),
        wf.paragraph("A quote", "quote", indent=1, align="justify"),
        wf.paragraph("print(1)", "code"),
        wf.paragraph(""),
    ]
    return doc


class WordFiles(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())

    def test_a_document_comes_back_as_it_went_in(self):
        doc = essay()
        wf.to_docx(doc, self.folder / "essay.docx", "Why we write")
        self.assertEqual(wf.from_docx(self.folder / "essay.docx"), doc)

    def test_it_is_a_word_document(self):
        wf.to_docx(essay(), self.folder / "essay.docx")
        with zipfile.ZipFile(self.folder / "essay.docx") as z:
            names = set(z.namelist())
            body = z.read("word/document.xml").decode()
            styles = z.read("word/styles.xml").decode()
        self.assertTrue({"[Content_Types].xml", "_rels/.rels", "word/document.xml", "word/styles.xml", "word/numbering.xml"} <= names)
        self.assertIn('w:val="Heading1"', body)
        self.assertIn('w:name w:val="heading 1"', styles)       # (so Word takes it for its own heading)
        self.assertIn('<w:pgSz w:w="11906"', body)              # A4
        self.assertIn("&lt;this&gt; &amp; that", body)
        self.assertIn("<w:tab />", body)

    def test_numbered_lists_count_again_after_a_break(self):
        ids, runs = wf._list_ids(essay())
        self.assertEqual(ids[5], ids[6])
        self.assertNotEqual(ids[6], ids[8])
        self.assertEqual(ids[3], 1)                             # (bullets share one)
        self.assertEqual(len(runs), 2)

    def test_a_line_break_in_word_is_a_paragraph_here(self):
        doc = wf.blank()
        doc["paragraphs"] = [{**wf.paragraph(), "runs": [{"text": "one\ntwo", "b": True}]}]
        wf.to_docx(doc, self.folder / "b.docx")
        back = wf.from_docx(self.folder / "b.docx")
        self.assertEqual([p["runs"] for p in back["paragraphs"]], [[{"text": "one", "b": True}], [{"text": "two", "b": True}]])

    def test_plain_text_and_markdown(self):
        doc = essay()
        wf.save(doc, self.folder / "e.txt")
        self.assertEqual((self.folder / "e.txt").read_text(), wf.plain(doc))
        self.assertEqual(wf.plain(wf.load(self.folder / "e.txt")), wf.plain(doc))
        md = wf.to_markdown(doc)
        self.assertIn("# Why we write", md)
        self.assertIn("**find out**", md)
        self.assertIn("  - nested", md)
        self.assertIn("1. first again", md)

    def test_runs_that_look_alike_are_one(self):
        self.assertEqual(wf.tidy_runs([{"text": "a", "b": True}, {"text": "b", "b": True}, {"text": ""}, {"text": "c"}]),
                         [{"text": "ab", "b": True}, {"text": "c"}])

    def test_what_word_writes_its_own_way_is_read(self):
        w = wf.W
        xml = (f'<w:document xmlns:w="{w}"><w:body>'
               '<w:p><w:pPr><w:pStyle w:val="Heading2"/><w:jc w:val="both"/></w:pPr>'
               '<w:hyperlink><w:r><w:rPr><w:b w:val="0"/><w:i/><w:highlight w:val="yellow"/></w:rPr><w:t>linked</w:t></w:r></w:hyperlink>'
               '<w:del><w:r><w:t>gone</w:t></w:r></w:del><w:ins><w:r><w:t> added</w:t></w:r></w:ins></w:p>'
               '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>in a table</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
               '</w:body></w:document>')
        with zipfile.ZipFile(self.folder / "word.docx", "w") as z:
            z.writestr("word/document.xml", xml)
        back = wf.from_docx(self.folder / "word.docx")
        self.assertEqual(back["paragraphs"][0]["style"], "h2")
        self.assertEqual(back["paragraphs"][0]["align"], "justify")
        self.assertEqual(back["paragraphs"][0]["runs"], [{"text": "linked", "i": True, "hl": "#ffff00"}, {"text": " added"}])
        self.assertEqual(back["paragraphs"][1]["runs"], [{"text": "in a table"}])


if __name__ == "__main__":
    unittest.main()


PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                    "1f15c4890000000d49444154789c6360f8cfc0f01f0005000201a2dd8d"
                    "a40000000049454e44ae426082")


class Pictures(unittest.TestCase):
    def test_a_picture_goes_into_the_file_and_comes_back_out(self):
        with tempfile.TemporaryDirectory() as d:
            picture = Path(d) / "lab.png"
            picture.write_bytes(PNG)
            doc = wf.blank()
            doc["paragraphs"] = [wf.paragraph("The lab"),
                                 {**wf.paragraph(align="center"), "runs": [{"text": wf.PICTURE,
                                                                            "picture": {"path": str(picture), "w": 480, "h": 320}}]},
                                 wf.paragraph("Pipettes, by A. Person, CC BY 4.0, Wikimedia Commons", align="center")]
            wf.save(doc, Path(d) / "essay.docx")
            with zipfile.ZipFile(Path(d) / "essay.docx") as z:
                self.assertEqual(z.read("word/media/image1.png"), PNG)
                self.assertIn(b'Extension="png"', z.read("[Content_Types].xml"))
                self.assertIn(b'Target="media/image1.png"', z.read("word/_rels/document.xml.rels"))
                self.assertIn(b"<wp:extent cx=\"4572000\" cy=\"3048000\"", z.read("word/document.xml"))
            back = wf.from_docx(Path(d) / "essay.docx", pictures=Path(d) / "out")
            run = back["paragraphs"][1]["runs"][0]
            self.assertEqual((run["text"], run["picture"]["w"], run["picture"]["h"]), (wf.PICTURE, 480, 320))
            self.assertEqual(Path(run["picture"]["path"]).read_bytes(), PNG)
            self.assertEqual(back["paragraphs"][1]["align"], "center")
            self.assertEqual(wf.plain(back), "The lab\n\nPipettes, by A. Person, CC BY 4.0, Wikimedia Commons")
            self.assertIn("![](", wf.to_markdown(back))

    def test_a_picture_whose_file_is_gone_is_left_out(self):
        doc = wf.blank()
        doc["paragraphs"] = [{**wf.paragraph(), "runs": [{"text": "a"}, {"text": wf.PICTURE, "picture": {"path": "/nowhere.png"}},
                                                          {"text": "b"}]}]
        with tempfile.TemporaryDirectory() as d:
            wf.save(doc, Path(d) / "x.docx")
            self.assertEqual(wf.plain(wf.from_docx(Path(d) / "x.docx")), "ab")

    def test_pictures_never_run_into_the_words_beside_them(self):
        runs = wf.tidy_runs([{"text": "a"}, {"text": wf.PICTURE, "picture": {"path": "p"}}, {"text": wf.PICTURE, "picture": {"path": "q"}},
                             {"text": "b"}])
        self.assertEqual([r.get("picture", {}).get("path") for r in runs], [None, "p", "q", None])
