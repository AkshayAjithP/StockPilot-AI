use std::path::Path;

use regex::Regex;
use sha2::{Digest, Sha256};
use thiserror::Error;

#[derive(Debug, Clone)]
pub struct ExtractedPage {
    /// 1-indexed PDF page number.
    pub page_number: usize,
    pub text: String,
}

#[derive(Debug, Clone)]
pub struct ExtractedPdf {
    pub pages: Vec<ExtractedPage>,
    pub page_count: usize,
    pub content_sha256: String,
}

#[derive(Debug, Error)]
pub enum PdfError {
    #[error("Failed to read PDF file '{path}': {source}")]
    Io {
        path: String,
        source: std::io::Error,
    },
    #[error("Invalid PDF file: missing %PDF- header")]
    InvalidHeader,
    #[error("Failed to extract PDF text: {0}")]
    Extraction(String),
    #[error("PDF contains no selectable text")]
    NoSelectableText,
}

pub fn sha256_hex(bytes: &[u8]) -> String {
    let mut hasher = Sha256::new();
    hasher.update(bytes);
    hex::encode(hasher.finalize())
}

/// Clean extraction artefacts while keeping line breaks needed to preserve
/// headings, bullet lists, and table rows.
pub fn clean_page_text(raw: &str) -> String {
    let multi_space = Regex::new(r"[ \t\u{00A0}]+").unwrap();
    let normalized = raw.replace("\r\n", "\n").replace('\r', "\n");

    let mut lines: Vec<String> = Vec::new();
    let mut blank_run = 0usize;

    for line in normalized.lines() {
        let collapsed = multi_space.replace_all(line, " ").trim().to_string();
        if collapsed.is_empty() {
            blank_run += 1;
            if blank_run <= 1 && !lines.is_empty() {
                lines.push(String::new());
            }
            continue;
        }
        blank_run = 0;

        // Drop standalone bare page-number artefacts like "12" or "Page 12 of 30"
        if is_bare_page_marker(&collapsed) {
            continue;
        }

        // Drop standalone orphan bullet/glyph lines emitted by pdf-extract
        if is_orphan_bullet(&collapsed) {
            continue;
        }

        // Re-join soft hyphenated word wraps (e.g. "inven-" + "tory") when the
        // previous line ends in a word character followed by '-' and next starts lowercase.
        if let Some(prev) = lines.last_mut()
            && prev.ends_with('-')
            && prev.len() >= 2
            && collapsed
                .chars()
                .next()
                .map(|c| c.is_ascii_lowercase())
                .unwrap_or(false)
            && prev
                .chars()
                .nth_back(1)
                .map(|c| c.is_ascii_alphabetic())
                .unwrap_or(false)
        {
            prev.pop();
            prev.push_str(&collapsed);
            continue;
        }

        lines.push(collapsed);
    }

    while lines.last().map(|l| l.is_empty()).unwrap_or(false) {
        lines.pop();
    }

    lines.join("\n")
}

fn is_bare_page_marker(line: &str) -> bool {
    if line.chars().all(|c| c.is_ascii_digit()) && line.len() <= 4 {
        return true;
    }
    let page_of = Regex::new(r"(?i)^page\s+\d+\s+(of|/)\s+\d+$").unwrap();
    page_of.is_match(line)
}

fn is_orphan_bullet(line: &str) -> bool {
    matches!(line, "•" | "·" | "▪" | "◦" | "–" | "—" | "-" | "*" | "●" | "○")
}

/// Normalize explicit page counters in a candidate header/footer line so e.g.
/// `SP-KB-02 · v1.0 · Page 2 of 13` matches `SP-KB-02 · v1.0 · Page 3 of 13`
/// without collapsing distinct body lines like `Step 1: ...` / `Step 2: ...`.
fn normalize_repeated_line(line: &str) -> String {
    let page_of = Regex::new(r"(?i)\bpage\s+\d+\s+(?:of|/)\s+\d+\b").unwrap();
    page_of.replace_all(line.trim(), "page # of #").to_lowercase()
}

/// Strip running headers and footers that repeat identically across the top/bottom
/// margin lines (first 2 or last 2 non-empty lines) of >= 3 pages (and at least
/// 40% of pages for docs >= 4 pp). Strictly document-agnostic.
pub fn strip_repeated_headers_footers(pages: &mut [ExtractedPage]) {
    use std::collections::{HashMap, HashSet};

    if pages.len() < 4 {
        return;
    }

    let mut page_freq: HashMap<String, usize> = HashMap::new();
    for page in pages.iter() {
        let non_empty: Vec<&str> = page
            .text
            .lines()
            .map(|l| l.trim())
            .filter(|l| !l.is_empty())
            .collect();
        let mut seen_on_page: HashSet<String> = HashSet::new();
        for line in non_empty
            .iter()
            .take(2)
            .chain(non_empty.iter().rev().take(2))
        {
            if line.len() > 140 {
                continue;
            }
            seen_on_page.insert(normalize_repeated_line(line));
        }
        for key in seen_on_page {
            *page_freq.entry(key).or_insert(0) += 1;
        }
    }

    let min_pages = ((pages.len() * 2) / 5).max(3);
    let repeated: HashSet<String> = page_freq
        .into_iter()
        .filter(|(k, count)| *count >= min_pages && k.len() >= 10)
        .map(|(k, _)| k)
        .collect();

    if repeated.is_empty() {
        return;
    }

    for page in pages.iter_mut() {
        let all_lines: Vec<&str> = page.text.lines().collect();
        let non_empty_idx: Vec<usize> = all_lines
            .iter()
            .enumerate()
            .filter(|(_, l)| !l.trim().is_empty())
            .map(|(i, _)| i)
            .collect();
        let mut margin_idx: HashSet<usize> = HashSet::new();
        for i in non_empty_idx
            .iter()
            .take(2)
            .chain(non_empty_idx.iter().rev().take(2))
        {
            margin_idx.insert(*i);
        }

        let filtered: Vec<&str> = all_lines
            .into_iter()
            .enumerate()
            .filter(|(i, line)| {
                if !margin_idx.contains(i) {
                    return true;
                }
                let trimmed = line.trim();
                if trimmed.is_empty() || trimmed.len() > 140 {
                    return true;
                }
                !repeated.contains(&normalize_repeated_line(trimmed))
            })
            .map(|(_, line)| line)
            .collect();
        page.text = filtered.join("\n").trim().to_string();
    }
}

pub fn extract_pdf_from_bytes(bytes: &[u8]) -> Result<ExtractedPdf, PdfError> {
    if bytes.len() < 5 || &bytes[..5] != b"%PDF-" {
        return Err(PdfError::InvalidHeader);
    }

    let content_sha256 = sha256_hex(bytes);
    let raw_pages = pdf_extract::extract_text_from_mem_by_pages(bytes)
        .map_err(|e| PdfError::Extraction(format!("{e}")))?;

    let mut pages = Vec::with_capacity(raw_pages.len());
    let mut has_any_text = false;

    for (idx, raw) in raw_pages.into_iter().enumerate() {
        let cleaned = clean_page_text(&raw);
        if !cleaned.is_empty() {
            has_any_text = true;
        }
        pages.push(ExtractedPage {
            page_number: idx + 1,
            text: cleaned,
        });
    }

    strip_repeated_headers_footers(&mut pages);

    if !has_any_text {
        return Err(PdfError::NoSelectableText);
    }

    let page_count = pages.len();
    Ok(ExtractedPdf {
        pages,
        page_count,
        content_sha256,
    })
}

pub fn extract_pdf_from_file(path: &Path) -> Result<ExtractedPdf, PdfError> {
    let bytes = std::fs::read(path).map_err(|source| PdfError::Io {
        path: path.display().to_string(),
        source,
    })?;
    extract_pdf_from_bytes(&bytes)
}
