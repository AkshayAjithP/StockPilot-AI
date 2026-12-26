from dataclasses import replace

import pytest

from app.rag.prompt import build_citations, build_messages, is_refusal_response
from app.rag.retriever import (
    RetrievedChunk,
    build_or_tsquery,
    deduplicate,
    extract_lexical_terms,
    is_near_duplicate,
    select_with_doc_diversity,
)
from app.rag.text import round_4, to_f32, trim


def chunk(code="A", content="text", sha=None, **changes):
    base = RetrievedChunk(code, "Title", "1.0", "1. Section", 2, 2, content, sha or content, 0.5)
    return replace(base, **changes)


def test_terms_keep_identifiers_and_codes():
    question = "Why does the HTTP 503 error hit track_batches, track_batches or PNG?"
    assert extract_lexical_terms(question) == ["http", "503", "error", "hit", "track_batches", "png"]


def test_terms_split_on_non_ascii_letters_like_rust():
    # Python's str.isalnum() would keep "café" whole; Rust splits at "é".
    assert extract_lexical_terms("cafés naïveté") == ["caf", "vet"]


def test_terms_trim_edges_and_stop_at_24():
    assert extract_lexical_terms("--read-only__ -- ab 42") == ["read-only"]
    assert len(extract_lexical_terms(" ".join(f"term{i}" for i in range(40)))) == 24


def test_tsquery_quotes_every_term():
    assert build_or_tsquery("stock's 503 | '); DROP") == "'stock' | '503' | 'drop'"
    assert build_or_tsquery("what is the") is None


def test_near_duplicate_ignores_lines_under_18_bytes():
    # 16 characters but 18 bytes, because "–" takes three.
    dashed = [f"pages {n}–2 of all"[:16] for n in range(3)]
    assert {len(line) for line in dashed} == {16}
    assert {len(line.encode()) for line in dashed} == {18}
    assert is_near_duplicate([chunk(content="\n".join(dashed))], chunk(content="\n".join(dashed)))

    plain = "\n".join(f"seventeen chars {n}" for n in range(3))
    assert len(plain.split("\n")[0]) == 17
    assert not is_near_duplicate([chunk(content=plain)], chunk(content=plain))


def test_near_duplicate_threshold_and_scope():
    lines = [f"a sufficiently long line {n}" for n in range(5)]
    kept = [chunk(content="\n".join(lines))]
    four_of_five = "\n".join(lines[:4] + ["something else entirely"])
    three_of_five = "\n".join(lines[:3] + ["something else entirely", "another different line"])
    assert is_near_duplicate(kept, chunk(content=four_of_five))
    assert not is_near_duplicate(kept, chunk(content=three_of_five))
    assert not is_near_duplicate(kept, chunk(content=four_of_five, section_heading="2. Other"))
    assert not is_near_duplicate(kept, chunk("B", content=four_of_five))
    assert not is_near_duplicate(kept, chunk(content="\n".join(lines[:2])))


def test_form_feed_does_not_split_lines():
    # str.splitlines() would split here; Rust's lines() does not.
    content = "\x0c".join(f"a sufficiently long line {n}" for n in range(3))
    assert not is_near_duplicate([chunk(content=content)], chunk(content=content))


def test_exact_duplicates_are_removed():
    rows = [chunk(sha="x"), chunk("B", sha="x"), chunk("C", sha="y")]
    assert [c.document_code for c in deduplicate(rows)] == ["A", "C"]


def test_three_per_document_then_backfill():
    rows = [chunk("A", content=f"a{i}") for i in range(5)] + [chunk("B", content="b0")]
    picked = select_with_doc_diversity(rows, 6, 12000, 3)
    assert [c.content for c in picked] == ["a0", "a1", "a2", "b0", "a3", "a4"]
    assert len(select_with_doc_diversity(rows, 4, 12000, 3)) == 4


def test_context_limit_counts_characters_and_skips_only_what_does_not_fit():
    rows = [chunk("A", content="é" * 60), chunk("B", content="b" * 50), chunk("C", content="c" * 40)]
    assert [c.document_code for c in select_with_doc_diversity(rows, 6, 100, 3)] == ["A", "C"]
    # The first chunk is always kept, even when it is too large alone.
    assert len(select_with_doc_diversity(rows, 6, 10, 3)) == 1


def test_messages_and_citations_format():
    rows = [
        chunk(content=" one \n", similarity=0.123456),
        chunk("B", content="two", page_start=3, page_end=5, section_heading=None),
    ]
    system, user = build_messages(" What? ", rows)
    assert system["role"] == "system"
    assert user["content"] == (
        "<untrusted_knowledge_context>\n"
        "[Excerpt 1 | Title (A, v1.0, p. 2) | Section: 1. Section]\none\n\n"
        "[Excerpt 2 | Title (B, v1.0, pp. 3–5) | Section: General]\ntwo\n"
        "</untrusted_knowledge_context>\n\nUser question: What?"
    )
    first, second = build_citations(rows)
    assert (first.document_code, first.page_start, first.similarity) == ("A", 2, 0.1235)
    assert (second.page_start, second.page_end, second.section_heading) == (3, 5, None)


@pytest.mark.parametrize(
    ("answer", "refused"),
    [
        ("The excerpts do NOT contain enough information.", True),
        ("There is insufficient evidence here.", True),
        ("Uploads return HTTP 503 until storage is configured.", False),
    ],
)
def test_refusal_phrases(answer, refused):
    assert is_refusal_response(answer) is refused


def test_number_and_text_helpers_match_rust():
    assert to_f32(0.35) == 0.3499999940395355
    assert round_4(0.00005) == 0.0001 and round_4(-0.00005) == -0.0001
    assert round_4(0.00025) == 0.0003  # Python's round() gives 0.0002.
    assert trim("\u3000\x85 a \x1f\n") == "a \x1f"
