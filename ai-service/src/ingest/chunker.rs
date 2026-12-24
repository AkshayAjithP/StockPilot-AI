use regex::Regex;

use crate::ingest::pdf::{ExtractedPage, sha256_hex};

/// Target chunk size and intra-section overlap in estimated tokens (~4 chars/token).
pub const TARGET_MIN_TOKENS: usize = 500;
pub const TARGET_MAX_TOKENS: usize = 800;
pub const OVERLAP_TOKENS: usize = 100;

#[derive(Debug, Clone)]
pub struct ChunkRecord {
    pub document_code: String,
    pub version: String,
    pub chunk_index: usize,
    pub section_heading: String,
    pub page_start: usize,
    pub page_end: usize,
    pub content: String,
    pub content_sha256: String,
    pub token_estimate: usize,
}

#[derive(Debug, Clone)]
struct TaggedLine {
    page_number: usize,
    text: String,
}

#[derive(Debug, Clone)]
struct Section {
    heading: String,
    lines: Vec<TaggedLine>,
}

/// Rough token estimate matching standard English subword tokenizers (~4 chars/token).
pub fn estimate_tokens(text: &str) -> usize {
    let chars = text.chars().count();
    if chars == 0 {
        0
    } else {
        (chars + 3) / 4
    }
}

/// Detect numbered headings such as `1. Document information`, `2.1 What StockPilot is`,
/// `10.3.2 Edge cases` while avoiding ordinary numbered list sentences.
pub fn detect_heading(line: &str) -> Option<String> {
    let trimmed = line.trim();
    if trimmed.is_empty() || trimmed.len() > 110 {
        return None;
    }
    let numbered = Regex::new(r"^(\d+(?:\.\d+){0,3})\.?\s+([A-Z][^\n]{2,95})$").unwrap();
    if let Some(caps) = numbered.captures(trimmed) {
        let num = caps.get(1)?.as_str();
        let rest = caps.get(2)?.as_str().trim();
        // Real section headings in SP-KB-01 do not end with a sentence period
        if rest.ends_with('.') {
            return None;
        }
        // Single-level numbered lines with commas are usually list items, not headings
        if !num.contains('.') && rest.contains(',') && rest.split_whitespace().count() > 5 {
            return None;
        }
        // Reject tiny numeric table codes / fragments
        let word_count = rest.split_whitespace().count();
        if word_count >= 1 && word_count <= 10 {
            return Some(trimmed.to_string());
        }
    }
    // Common unnumbered structural section markers
    let lower = trimmed.to_ascii_lowercase();
    if matches!(
        lower.as_str(),
        "version history" | "troubleshooting" | "glossary" | "document information" | "known limitations"
    ) {
        return Some(trimmed.to_string());
    }
    None
}

/// Group contiguous lines into logical blocks (blank-line separated paragraphs,
/// bullet lists, or table blocks) so tables and definitions stay intact when possible.
fn split_into_blocks(lines: &[TaggedLine]) -> Vec<Vec<TaggedLine>> {
    let mut blocks: Vec<Vec<TaggedLine>> = Vec::new();
    let mut current: Vec<TaggedLine> = Vec::new();

    for line in lines {
        if line.text.is_empty() {
            if !current.is_empty() {
                blocks.push(std::mem::take(&mut current));
            }
            continue;
        }
        current.push(line.clone());
    }
    if !current.is_empty() {
        blocks.push(current);
    }
    blocks
}

fn format_block(block: &[TaggedLine]) -> String {
    block
        .iter()
        .map(|l| l.text.as_str())
        .collect::<Vec<_>>()
        .join("\n")
}

/// Heading-aware chunker that:
/// 1. Splits into logical sections at detected headings.
/// 2. Never merges unrelated sections into the same chunk.
/// 3. Keeps tables/lists/paragraphs together up to `max_tokens`.
/// 4. Applies intra-section overlap only when a single section spans multiple chunks.
pub fn chunk_pages(
    pages: &[ExtractedPage],
    document_code: &str,
    version: &str,
    max_tokens: usize,
    overlap_tokens: usize,
) -> Vec<ChunkRecord> {
    let max_t = max_tokens.max(120);
    let overlap_t = overlap_tokens.min(max_t / 3);

    // Step 1: Partition document into sections without crossing heading boundaries
    let mut sections: Vec<Section> = Vec::new();
    let mut current = Section {
        heading: "Document Overview".to_string(),
        lines: Vec::new(),
    };

    for page in pages {
        for raw_line in page.text.lines() {
            let trimmed = raw_line.trim();
            if let Some(heading) = detect_heading(trimmed) {
                // Only flush previous section if it has content beyond its own heading line
                // (prevents 3-token orphan chunks when `2. Intro` is immediately followed by `2.1 What...`).
                let non_empty_count = current.lines.iter().filter(|l| !l.text.is_empty()).count();
                if non_empty_count > 1 {
                    sections.push(current);
                    current = Section {
                        heading,
                        lines: vec![TaggedLine {
                            page_number: page.page_number,
                            text: trimmed.to_string(),
                        }],
                    };
                } else {
                    current.heading = heading;
                    current.lines.clear();
                    current.lines.push(TaggedLine {
                        page_number: page.page_number,
                        text: trimmed.to_string(),
                    });
                }
            } else {
                current.lines.push(TaggedLine {
                    page_number: page.page_number,
                    text: trimmed.to_string(),
                });
            }
        }
        // Preserve soft page break boundary
        current.lines.push(TaggedLine {
            page_number: page.page_number,
            text: String::new(),
        });
    }
    if !current.lines.iter().all(|l| l.text.is_empty()) {
        sections.push(current);
    }

    // Step 2: Chunk each section independently (never merge unrelated sections)
    let mut chunks: Vec<ChunkRecord> = Vec::new();
    for section in sections {
        let blocks = split_into_blocks(&section.lines);
        if blocks.is_empty() {
            continue;
        }

        let mut active_blocks: Vec<Vec<TaggedLine>> = Vec::new();
        let mut active_tokens = 0usize;

        let flush = |active: &mut Vec<Vec<TaggedLine>>, out: &mut Vec<ChunkRecord>| {
            if active.is_empty() {
                return;
            }
            let page_start = active
                .iter()
                .flat_map(|b| b.iter().map(|l| l.page_number))
                .min()
                .unwrap_or(1);
            let page_end = active
                .iter()
                .flat_map(|b| b.iter().map(|l| l.page_number))
                .max()
                .unwrap_or(page_start);
            let content = active
                .iter()
                .map(|b| format_block(b))
                .collect::<Vec<_>>()
                .join("\n\n");
            let token_estimate = estimate_tokens(&content);
            let content_sha256 = sha256_hex(content.as_bytes());
            out.push(ChunkRecord {
                document_code: document_code.to_string(),
                version: version.to_string(),
                chunk_index: out.len(),
                section_heading: section.heading.clone(),
                page_start,
                page_end,
                content,
                content_sha256,
                token_estimate,
            });
        };

        for block in blocks {
            let block_text = format_block(&block);
            let block_tokens = estimate_tokens(&block_text);

            // If a single block exceeds max_tokens, split it on line boundaries without dropping text
            if block_tokens > max_t {
                if !active_blocks.is_empty() {
                    flush(&mut active_blocks, &mut chunks);
                    active_blocks.clear();
                    active_tokens = 0;
                }
                let mut sub: Vec<TaggedLine> = Vec::new();
                let mut sub_tokens = 0usize;
                for line in block {
                    let lt = estimate_tokens(&line.text);
                    if !sub.is_empty() && sub_tokens + lt > max_t {
                        let mut wrap = vec![sub];
                        flush(&mut wrap, &mut chunks);
                        sub = Vec::new();
                        sub_tokens = 0;
                    }
                    sub_tokens += lt + 1;
                    sub.push(line);
                }
                if !sub.is_empty() {
                    active_blocks.push(sub);
                    active_tokens = sub_tokens;
                }
                continue;
            }

            if !active_blocks.is_empty() && active_tokens + block_tokens > max_t {
                flush(&mut active_blocks, &mut chunks);

                // Intra-section overlap: retain trailing block(s) up to overlap_tokens
                let mut carry: Vec<Vec<TaggedLine>> = Vec::new();
                let mut carry_tokens = 0usize;
                for prev_b in active_blocks.iter().rev() {
                    let pt = estimate_tokens(&format_block(prev_b));
                    if carry_tokens + pt <= overlap_t && carry.len() < 2 {
                        carry.push(prev_b.clone());
                        carry_tokens += pt;
                    } else {
                        break;
                    }
                }
                carry.reverse();
                active_blocks = carry;
                active_tokens = carry_tokens;
            }

            active_blocks.push(block);
            active_tokens += block_tokens;
        }

        flush(&mut active_blocks, &mut chunks);
    }

    chunks
}
