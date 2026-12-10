"""RFP intake: PDF to Markdown and readability metrics. No model, no network and no database."""

import nltk
import pytest
from tests.rfp_pdf import write_pdf

from data.pipelines.rfp_intake import metrics
from data.pipelines.rfp_intake.convert import (
    TABLES_HEADING,
    ConversionError,
    _clean,
    pdf_to_markdown,
)


def test_the_text_of_a_pdf_becomes_markdown(tmp_path):
    pdf = write_pdf(tmp_path / "rfp.pdf", ["REQUEST FOR PROPOSAL", "Formación en liderazgo para 40 participantes"])
    text = pdf_to_markdown(pdf)
    assert "REQUEST FOR PROPOSAL" in text
    assert "Formación en liderazgo para 40 participantes" in text
    assert TABLES_HEADING not in text


def test_each_table_row_keeps_its_value_next_to_it(tmp_path):
    table = [["Criterion", "Weight"], ["Retail experience", "30%"], ["Price", "25%"]]
    text = pdf_to_markdown(write_pdf(tmp_path / "rfp.pdf", ["Evaluation Criteria"], table))
    appended = text.split(TABLES_HEADING)[1]
    assert "| Criterion | Weight |" in appended
    assert "| Retail experience | 30% |" in appended
    assert "| Price | 25% |" in appended


def test_unmapped_glyphs_become_bullets_or_disappear():
    assert _clean("(cid:127) First\n  (cid:127) Second") == "- First\n- Second"
    assert _clean("Retail (cid:3)Group") == "Retail Group"


@pytest.mark.parametrize(
    ("content", "message"),
    [(b"hello, I am not a PDF", "not a PDF"), (b"%PDF-1.4\nbroken", "damaged|no extractable text"), (b"", "not a PDF")],
)
def test_a_file_that_cannot_be_read_is_refused(tmp_path, content, message):
    path = tmp_path / "bad.pdf"
    path.write_bytes(content)
    with pytest.raises(ConversionError, match=message):
        pdf_to_markdown(path)


def test_a_missing_file_is_refused(tmp_path):
    with pytest.raises(ConversionError, match="cannot be read"):
        pdf_to_markdown(tmp_path / "nothing.pdf")


def test_a_pdf_without_text_is_refused(tmp_path):
    with pytest.raises(ConversionError, match="no extractable text"):
        pdf_to_markdown(write_pdf(tmp_path / "empty.pdf", []))


def test_a_short_document_has_its_size_but_no_scores(monkeypatch):
    def too_short(text):
        raise metrics.ReadabilityException("100 words required.")

    monkeypatch.setattr(metrics, "Readability", too_short)
    result = metrics.readability_metrics("Please send us a demo.")
    assert result["word_count"] == 5
    assert result["estimated_tokens"] == 6
    assert [result[name] for name in metrics.SCORES] == [None, None, None]
    assert "100 palabras" in result["note"]


def test_the_appended_tables_count_for_the_cost_but_not_for_the_size_or_the_scores():
    body = "Price is twenty five percent"
    with_tables = f"{body}\n\n{TABLES_HEADING}\n\n| Price | 25% |"
    plain, extended = metrics.readability_metrics(body), metrics.readability_metrics(with_tables)
    assert extended["estimated_tokens"] > plain["estimated_tokens"]  # the agents read the tables too
    assert {**extended, "estimated_tokens": 0} == {**plain, "estimated_tokens": 0}


def test_missing_nltk_data_does_not_stop_the_intake(monkeypatch):
    def no_data(text):
        raise LookupError("Resource 'punkt_tab' not found")

    monkeypatch.setattr(metrics, "Readability", no_data)
    result = metrics.readability_metrics("one two three")
    assert result["word_count"] == 3
    assert result["flesch"] is None
    assert "punkt_tab" in result["note"]


def _has_punkt() -> bool:
    try:
        nltk.data.find("tokenizers/punkt_tab/english/")
    except LookupError:
        return False
    return True


@pytest.mark.skipif(not _has_punkt(), reason="nltk punkt_tab data not installed")
def test_a_long_document_gets_real_scores():
    result = metrics.readability_metrics("We need support agents for our customers in Miami. " * 20)
    assert result["word_count"] == 180
    assert all(isinstance(result[name], float) for name in metrics.SCORES)
    assert result["note"] == metrics.LANGUAGE_NOTE
