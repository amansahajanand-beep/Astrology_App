import pytest

from app.services.knowledge.chunking import chunk_text
from app.services.knowledge.extraction import ExtractionError, extract_text
from app.services.knowledge.taxonomy import TOPICS, suggest_tags, suggest_topic

DOC = """# Chapter 1: Houses

The tenth house governs career and profession. Saturn in the 10th house gives steady effort.

The seventh house relates to marriage and the spouse.

CHAPTER 2 - REMEDIES

Mantra and charity are traditional remedies for a weak Jupiter."""


def test_chunk_headings_and_split():
    cs = chunk_text(DOC)
    assert [c.heading for c in cs] == ["Chapter 1: Houses", "Chapter 2 - REMEDIES"] or len(cs) == 2
    assert cs[0].heading.startswith("Chapter 1") and "seventh house" in cs[0].text
    assert cs[1].heading.upper().startswith("CHAPTER 2") and "Mantra" in cs[1].text


def test_chunk_respects_max_and_loses_nothing():
    para = " ".join(f"Sentence number {i} about Jupiter." for i in range(200))
    cs = chunk_text(para, max_chars=500)
    assert all(len(c.text) <= 500 for c in cs) and len(cs) > 5
    assert " ".join(c.text for c in cs).replace("\n\n", " ").split() == para.split()


def test_chunk_unbroken_text_and_empty():
    cs = chunk_text("x" * 100 + " " + "y" * 3000, max_chars=1200)
    assert all(len(c.text) <= 1200 for c in cs)
    assert chunk_text("  \n\n  ") == []


def test_tags_and_topic():
    t = suggest_tags("Saturn in the 10th house and the seventh house; Mars in Aries near Ashwini.")
    assert t["planets"] == ["Mars", "Saturn"] and t["houses"] == [7, 10]
    assert t["signs"] == ["Aries"] and t["nakshatras"] == ["Ashwini"]
    assert suggest_topic("The Vimshottari dasha of Rahu") == "dasha"
    assert suggest_topic("Nothing relevant here", "remedies") == "remedies"
    assert suggest_topic("Nothing relevant here") == "general"
    assert "general" in TOPICS


def test_extraction():
    assert extract_text("a.txt", "héllo".encode()) == "héllo"
    for name, data in (("a.exe", b"x"), ("a.txt", b"\xff\xfe\x00bad"), ("a.pdf", b"not a pdf")):
        with pytest.raises(ExtractionError):
            extract_text(name, data)
    with pytest.raises(ExtractionError):
        extract_text("a.txt", b"0" * (10 * 1024 * 1024 + 1))


def test_pdf_extraction():
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            None, b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    stream = b"BT /F1 12 Tf 20 100 Td (Jupiter rules Sagittarius) Tj ET"
    objs[3] = b"<</Length %d>>\nstream\n" % len(stream) + stream + b"\nendstream"
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer<</Root 1 0 R/Size 6>>\nstartxref\n%d\n%%%%EOF" % xref
    assert "Jupiter rules Sagittarius" in extract_text("a.pdf", out)
