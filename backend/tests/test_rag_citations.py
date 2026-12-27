"""Regression tests for inline citation validation and E06/E13/E14/E15/E21."""

from app.rag.prompt import (
    SYSTEM_GROUNDING_PROMPT,
    build_citations,
    validate_inline_citations,
)
from app.rag.retriever import RetrievedChunk


def _chunk(
    code: str,
    version: str,
    page_start: int,
    page_end: int,
    page_count: int | None,
    heading: str = "Section",
) -> RetrievedChunk:
    return RetrievedChunk(
        document_code=code,
        document_title=f"Title {code}",
        version=version,
        section_heading=heading,
        page_start=page_start,
        page_end=page_end,
        content=f"Content for {code} {page_start}-{page_end}",
        content_sha256=f"{code}-{page_start}-{page_end}",
        similarity=0.8,
        document_page_count=page_count,
    )


def test_e06_widened_unretrieved_page_range_is_removed_and_valid_kept():
    chunks = [
        _chunk("SP-KB-04", "1.0", 5, 5, 8, "6.2 Approval"),
        _chunk("SP-KB-04", "1.0", 4, 4, 8, "4.2 Partial receipts"),
        _chunk("SP-KB-04", "1.0", 7, 7, 8, "5 Insufficient Stock"),
        _chunk("SP-KB-02", "1.0", 6, 6, 13, "4.2 Approval and stock reservation"),
    ]
    raw = (
        "Approval is blocked unless overridden [SP-KB-04, v1.0, pp. 5–6]. "
        "Override metadata is stored [SP-KB-04, v1.0, pp. 5–6; SP-KB-02, v1.0, p. 6]. "
        "Recorded in audit events [SP-KB-04, v1.0, p. 5; SP-KB-02, v1.0, p. 6]."
    )
    res = validate_inline_citations(raw, chunks)
    assert res.removed_citations == ["SP-KB-04, v1.0, pp. 5–6", "SP-KB-04, v1.0, pp. 5–6"]
    assert res.answer == (
        "Approval is blocked unless overridden. "
        "Override metadata is stored [SP-KB-02, v1.0, p. 6]. "
        "Recorded in audit events [SP-KB-04, v1.0, p. 5; SP-KB-02, v1.0, p. 6]."
    )


def test_e13_nonexistent_sp_kb_05_removed_from_multi_citation():
    chunks = [_chunk("SP-KB-03", "1.0", 3, 4, 11, "2.2 Assignments")]
    raw = (
        "Cross-company access returns 403 or 404 [SP-KB-03, v1.0, pp. 3–4]. "
        "Staff get one warehouse [SP-KB-03, v1.0, p. 3; SP-KB-05, v1.0, p. 17]."
    )
    res = validate_inline_citations(raw, chunks)
    assert res.removed_citations == ["SP-KB-05, v1.0, p. 17"]
    assert res.answer == (
        "Cross-company access returns 403 or 404 [SP-KB-03, v1.0, pp. 3–4]. "
        "Staff get one warehouse [SP-KB-03, v1.0, p. 3]."
    )


def test_e14_unretrieved_doc_and_page_past_doc_length_removed():
    chunks = [_chunk("SP-KB-02", "1.0", 9, 10, 13, "9.1 WAC")]
    raw = "FIFO is deferred [SP-KB-02, v1.0, p. 9; SP-KB-04, v1.0, p. 10]."
    res = validate_inline_citations(raw, chunks)
    assert res.removed_citations == ["SP-KB-04, v1.0, p. 10"]
    assert res.answer == "FIFO is deferred [SP-KB-02, v1.0, p. 9]."


def test_e15_solo_nonexistent_sp_kb_05_removed_preserving_answer_text():
    chunks = [_chunk("SP-KB-02", "1.0", 8, 9, 13, "8.2 Sales returns")]
    raw = (
        "Damaged serials can be marked as DAMAGED rather than AVAILABLE "
        "[SP-KB-05, v1.0, p. 8].\n\nFurther details are not documented."
    )
    res = validate_inline_citations(raw, chunks)
    assert res.removed_citations == ["SP-KB-05, v1.0, p. 8"]
    assert res.answer == (
        "Damaged serials can be marked as DAMAGED rather than AVAILABLE.\n\n"
        "Further details are not documented."
    )


def test_e21_unretrieved_single_page_removed_and_prompt_enforces_exact_roles():
    chunks = [
        _chunk("SP-KB-01", "1.0", 20, 21, 30, "10.3 Sales approval"),
        _chunk("SP-KB-02", "1.0", 4, 4, 13, "2.3 PO approval"),
        _chunk("SP-KB-02", "1.0", 6, 6, 13, "4.2 Approval and stock reservation"),
        _chunk("SP-KB-04", "1.0", 5, 5, 8, "6.2 Approval"),
    ]
    raw = (
        "Only Super Admin and Company Admin can approve sales orders "
        "[SP-KB-01, v1.0, pp. 20–21]. Override rules apply [SP-KB-02, v1.0, p. 5]."
    )
    res = validate_inline_citations(raw, chunks)
    assert res.removed_citations == ["SP-KB-02, v1.0, p. 5"]
    assert res.answer == (
        "Only Super Admin and Company Admin can approve sales orders "
        "[SP-KB-01, v1.0, pp. 20–21]. Override rules apply."
    )
    assert 'generic term such as "manager"' in SYSTEM_GROUNDING_PROMPT
    assert "ONLY cite document codes, versions, and page numbers" in SYSTEM_GROUNDING_PROMPT


def test_version_mismatch_page_overflow_and_malformed_codes_rejected():
    chunks = [_chunk("SP-KB-04", "1.0", 1, 8, 8)]
    raw = (
        "Wrong version [SP-KB-04, v2.0, p. 4]. "
        "Past page count [SP-KB-04, v1.0, p. 9]. "
        "Reversed [SP-KB-04, v1.0, pp. 6–4]. "
        "Missing page [SP-KB-05]. "
        "Valid comma list [SP-KB-04, v1.0, pp. 1, 5, 8]."
    )
    res = validate_inline_citations(raw, chunks)
    assert res.removed_citations == [
        "SP-KB-04, v2.0, p. 4",
        "SP-KB-04, v1.0, p. 9",
        "SP-KB-04, v1.0, pp. 6–4",
        "SP-KB-05",
    ]
    assert res.answer == (
        "Wrong version. Past page count. Reversed. Missing page. "
        "Valid comma list [SP-KB-04, v1.0, pp. 1, 5, 8]."
    )


def test_non_citation_brackets_and_markdown_links_preserved():
    chunks = [_chunk("SP-KB-01", "1.0", 4, 4, 30)]
    raw = (
        "Status is [DRAFT] or [POSTED]. See [SP-KB-01 docs](/api/v1/ai/documents/SP-KB-01) "
        "for details [SP-KB-01, v1.0, p. 4]."
    )
    res = validate_inline_citations(raw, chunks)
    assert res.removed_citations == []
    assert res.answer == raw


def test_build_citations_filters_corrupt_metadata_and_keeps_valid():
    valid = _chunk("SP-KB-01", "1.0", 4, 5, 30, "3.3 Roles")
    overflow = _chunk("SP-KB-04", "1.0", 7, 10, 8, "Bad overflow")
    zero_page = _chunk("SP-KB-02", "1.0", 0, 2, 13, "Bad zero")
    inverted = _chunk("SP-KB-03", "1.0", 5, 3, 11, "Bad inverted")
    citations = build_citations([valid, overflow, zero_page, inverted])
    assert len(citations) == 1
    assert citations[0].document_code == "SP-KB-01"
    assert citations[0].page_start == 4
    assert citations[0].page_end == 5
