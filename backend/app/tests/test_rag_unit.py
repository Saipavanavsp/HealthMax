"""Pure-logic tests: PDF extraction, chunking, citation verification, safety, embeddings."""

from __future__ import annotations

import pytest

pytest.importorskip("pdfplumber", reason="pdfplumber unavailable in this environment")

from app.rag.chunking import chunk_pages
from app.rag.embeddings import HashEmbeddings
from app.rag.grounding import SourcePassage, best_sentence, build_user_prompt, extractive, parse_and_verify
from app.rag.pdf import PDFError, extract, validate_upload
from app.rag.safety import check_urgent
from app.tests.pdf_fixtures import make_blank_pdf, make_pdf

SOURCES = [
    SourcePassage(
        1,
        "A resting heart rate between 55 and 85 beats per minute was considered typical in the programme.",
        "Zentara Test Protocol",
        1,
    ),
    SourcePassage(
        2,
        "Programme coordinators reported that participants slept an average of 7.1 hours per night.",
        "Zentara Test Protocol",
        2,
    ),
]


# ------------------------------------------------------------------ PDF + chunking


def test_extracts_text_and_tables_per_page() -> None:
    pages = extract(make_pdf())
    assert [p.number for p in pages] == [1, 2]
    assert "resting heart rate" in pages[0].text.lower()
    assert pages[0].tables and "Resting heart rate | 55-85 | bpm" in pages[0].tables[0]
    assert "55-85" not in pages[0].text  # table text is not duplicated into the page text
    assert "7.1 hours" in pages[1].text


def test_chunks_never_cross_pages_and_keep_tables() -> None:
    chunks = chunk_pages(extract(make_pdf()))
    assert {c.page for c in chunks} == {1, 2}
    assert any(c.kind == "table" and c.page == 1 for c in chunks)
    assert all(("7.1 hours" not in c.text) or c.page == 2 for c in chunks)
    long = extract(make_pdf(pages=["Sentence about walking programmes and heart rate. " * 120], table=None))
    pieces = chunk_pages(long)
    assert len(pieces) > 3 and all(len(c.text) <= 1000 for c in pieces)


@pytest.mark.parametrize(
    ("data", "name", "msg"),
    [
        (b"hello", "x.pdf", "not a PDF"),
        (b"%PDF-1.7 ...", "x.docx", "PDF file"),
    ],
)
def test_upload_validation(data: bytes, name: str, msg: str) -> None:
    with pytest.raises(PDFError, match=msg):
        validate_upload(data, name)


def test_blank_and_corrupt_pdfs_rejected() -> None:
    with pytest.raises(PDFError, match="No text could be found"):
        extract(make_blank_pdf())  # OCR is tried (the page has no text layer) and finds nothing
    with pytest.raises(PDFError, match="could not be read"):
        extract(b"%PDF-1.4\n%garbage that is not a pdf")


# ------------------------------------------------------------------ grounding / verification


def test_valid_answer_is_kept_with_citations() -> None:
    raw = """SOURCE FACTS:
- A resting heart rate between 55 and 85 beats per minute was considered typical in the programme [S1]
- Participants slept an average of 7.1 hours per night [S2]
EXPLANATION:
In this programme, a heart rate in that band was normal, and people slept about seven hours."""
    g = parse_and_verify(raw, SOURCES)
    assert not g.insufficient and len(g.facts) == 2 and not g.removed
    assert g.facts[0].citations == [1] and g.facts[1].citations == [2]
    assert g.explanation and "seven hours" in g.explanation


def test_hallucinations_are_removed() -> None:
    raw = """<think>internal reasoning that must never be shown</think>
SOURCE FACTS:
- A resting heart rate between 55 and 85 beats per minute was considered typical [S1]
- A resting heart rate between 40 and 120 beats per minute is safe for everyone [S1]
- Participants should take 500 mg of magnesium daily [S7]
- Walking cures heart disease
EXPLANATION:
Most people need 9 hours of sleep."""
    g = parse_and_verify(raw, SOURCES)
    assert [f.text for f in g.facts] == [
        "A resting heart rate between 55 and 85 beats per minute was considered typical"
    ]
    reasons = [r.reason for r in g.removed]
    assert any("40" in (r or "") for r in reasons)  # number not in the cited passage
    assert sum("no valid citation" in (r or "") for r in reasons) == 2  # [S7] does not exist; no citation at all
    assert g.explanation is None and "9" in (g.explanation_withheld_reason or "")
    assert "internal reasoning" not in str(g)


def test_paraphrase_that_drifts_from_the_source_is_removed() -> None:
    raw = "SOURCE FACTS:\n- Coordinators prescribed melatonin to improve participants' insomnia [S2]"
    g = parse_and_verify(raw, SOURCES)
    assert g.insufficient and g.removed and "key words" in (g.removed[0].reason or "")


def test_citation_removal_leaves_clean_punctuation() -> None:
    raw = "SOURCE FACTS:\n- Participants slept an average of 7.1 hours per night [S2] ."
    assert parse_and_verify(raw, SOURCES).facts[0].text == "Participants slept an average of 7.1 hours per night."


def test_table_quote_keeps_header_and_matching_row() -> None:
    from app.rag.grounding import best_table_rows

    table = "Measurement | Typical range | Unit\nResting heart rate | 55-85 | bpm\nSleep | 6-9 | hours"
    assert (
        best_table_rows(table, "typical sleep 6-9 hours") == "Measurement | Typical range | Unit\nSleep | 6-9 | hours"
    )
    assert best_table_rows(table, "resting heart rate 55-85").endswith("Resting heart rate | 55-85 | bpm")


def test_insufficient_evidence_marker() -> None:
    assert parse_and_verify("INSUFFICIENT_EVIDENCE", SOURCES).insufficient


def test_prompt_marks_sources_as_untrusted_and_numbers_them() -> None:
    p = build_user_prompt("What was typical?", SOURCES)
    assert '<source id="S1"' in p and 'page="2"' in p and p.endswith("QUESTION: What was typical?")


def test_extractive_quotes_verbatim() -> None:
    g = extractive("How long did participants sleep?", SOURCES)
    assert all(f.verified for f in g.facts)
    assert g.facts[0].text in SOURCES[0].text
    assert "7.1 hours" in best_sentence(SOURCES[1].text, "sleep hours")


# ------------------------------------------------------------------ safety + embeddings


@pytest.mark.parametrize(
    "q",
    ["I have crushing chest pain right now", "my dad can't breathe", "I want to kill myself", "possible overdose?"],
)
def test_urgent_language_detected(q: str) -> None:
    msg = check_urgent(q)
    assert msg and "emergency" in msg


def test_ordinary_question_not_urgent() -> None:
    assert check_urgent("What is a typical resting heart rate?") is None


def test_hash_embeddings_are_deterministic_and_lexical() -> None:
    e = HashEmbeddings(384)
    a, b = e.embed_query("resting heart rate"), e.embed_query("resting heart rate")
    assert a == b and len(a) == 384
    import numpy as np

    sim_related = float(np.dot(a, e.embed_documents(["the resting heart rate was recorded"])[0]))
    sim_unrelated = float(np.dot(a, e.embed_documents(["hydration during hot weather"])[0]))
    assert sim_related > sim_unrelated
