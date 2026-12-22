"""G-15 — Zero-dependency pure-Python PDF 1.4 generator for StockPilot AI documents.

Produces valid, multi-page PDF files with:
- Standard built-in Helvetica / Helvetica-Bold fonts (universally supported, zero native deps).
- StockPilot AI branding header, document title, number, and status.
- Company/party metadata block.
- Paginated tables that automatically break across pages and repeat column headers.
- Totals summary and signature / approval footer.
"""

from typing import Sequence


def _esc(text: str) -> str:
    safe = text.encode("latin-1", "replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _trunc(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[: max(0, max_chars - 1)] + "…"


class _PdfDocBuilder:
    PAGE_W = 595
    PAGE_H = 842
    MARGIN = 40
    LINE_H = 14

    def __init__(self) -> None:
        self.pages: list[list[str]] = []
        self.cur: list[str] = []
        self.y = self.PAGE_H - self.MARGIN
        self._new_page()

    def _new_page(self) -> None:
        if self.cur:
            self.pages.append(self.cur)
        self.cur = []
        self.y = self.PAGE_H - self.MARGIN

    def text(self, x: float, y: float, value: str, *, size: int = 9, bold: bool = False) -> None:
        font = "/F2" if bold else "/F1"
        self.cur.append(f"BT {font} {size} Tf 1 0 0 1 {x:.1f} {y:.1f} Tm ({_esc(value)}) Tj ET")

    def rect_fill(self, x: float, y: float, w: float, h: float, r: float, g: float, b: float) -> None:
        self.cur.append(f"{r:.3f} {g:.3f} {b:.3f} rg {x:.1f} {y:.1f} {w:.1f} {h:.1f} re f 0 0 0 rg")

    def line(self, x1: float, y1: float, x2: float, y2: float) -> None:
        self.cur.append(f"0.7 0.7 0.75 RG 0.5 w {x1:.1f} {y1:.1f} m {x2:.1f} {y2:.1f} l S 0 0 0 RG")

    def finalize_bytes(self) -> bytes:
        if self.cur:
            self.pages.append(self.cur)
            self.cur = []

        # Objects:
        # 1: Catalog, 2: Pages, 3: F1 Helvetica, 4: F2 Helvetica-Bold
        # Then for each page: Page obj + Content stream obj
        objs: list[bytes] = []
        page_obj_ids: list[int] = []

        objs.append(b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n")
        objs.append(b"")  # placeholder for 2 0 obj (Pages)
        objs.append(b"3 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n")
        objs.append(b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >> endobj\n")

        total_pages = len(self.pages)
        for idx, ops in enumerate(self.pages, start=1):
            ops_with_footer = list(ops) + [
                f"BT /F1 8 Tf 1 0 0 1 {self.MARGIN:.1f} 22.0 Tm (StockPilot AI — Page {idx} of {total_pages}) Tj ET"
            ]
            stream_data = "\n".join(ops_with_footer).encode("latin-1", "replace")
            page_id = len(objs) + 1
            content_id = page_id + 1
            page_obj_ids.append(page_id)
            objs.append(
                f"{page_id} 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 {self.PAGE_W} {self.PAGE_H}] "
                f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {content_id} 0 R >> endobj\n".encode("ascii")
            )
            objs.append(
                f"{content_id} 0 obj << /Length {len(stream_data)} >> stream\n".encode("ascii")
                + stream_data
                + b"\nendstream endobj\n"
            )

        kids = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
        objs[1] = f"2 0 obj << /Type /Pages /Kids [{kids}] /Count {len(page_obj_ids)} >> endobj\n".encode("ascii")

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets: list[int] = [0]
        for obj in objs:
            offsets.append(len(out))
            out.extend(obj)

        xref_pos = len(out)
        out.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
        out.extend(b"0000000000 65535 f \n")
        for off in offsets[1:]:
            out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
        out.extend(
            f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
        )
        return bytes(out)


def render_document_pdf(
    *,
    doc_title: str,
    doc_number: str,
    status: str,
    company_name: str,
    metadata: Sequence[tuple[str, str]],
    columns: Sequence[tuple[str, float, int]],
    rows: Sequence[Sequence[str]],
    totals: Sequence[tuple[str, str]] = (),
    footer_notes: Sequence[str] = (),
) -> bytes:
    """Render a professional, multi-page StockPilot PDF document.

    ``columns`` entries are ``(header_label, x_offset_from_margin, max_chars)``.
    """
    pdf = _PdfDocBuilder()
    m = pdf.MARGIN
    content_w = pdf.PAGE_W - 2 * m

    def draw_header() -> None:
        pdf.rect_fill(m, pdf.y - 42, content_w, 42, 0.09, 0.14, 0.25)
        pdf.cur.append("1 1 1 rg")
        pdf.text(m + 12, pdf.y - 20, f"STOCKPILOT AI  |  {doc_title.upper()}", size=12, bold=True)
        pdf.text(m + 12, pdf.y - 34, f"{company_name}   •   {doc_number}   •   Status: {status}", size=9)
        pdf.cur.append("0 0 0 rg")
        pdf.y -= 58

    def draw_table_header() -> None:
        pdf.rect_fill(m, pdf.y - 16, content_w, 16, 0.92, 0.94, 0.97)
        for label, x_off, _ in columns:
            pdf.text(m + x_off + 4, pdf.y - 11, label, size=8, bold=True)
        pdf.y -= 20

    draw_header()

    # Metadata block
    for i in range(0, len(metadata), 2):
        left = metadata[i]
        pdf.text(m, pdf.y, f"{left[0]}: ", size=9, bold=True)
        pdf.text(m + 95, pdf.y, _trunc(left[1], 36), size=9)
        if i + 1 < len(metadata):
            right = metadata[i + 1]
            pdf.text(m + 275, pdf.y, f"{right[0]}: ", size=9, bold=True)
            pdf.text(m + 370, pdf.y, _trunc(right[1], 30), size=9)
        pdf.y -= pdf.LINE_H

    pdf.y -= 8
    pdf.line(m, pdf.y, m + content_w, pdf.y)
    pdf.y -= 10

    draw_table_header()
    for row in rows:
        if pdf.y < 85:
            pdf._new_page()
            draw_header()
            draw_table_header()
        for col_idx, (_, x_off, max_chars) in enumerate(columns):
            val = row[col_idx] if col_idx < len(row) else ""
            pdf.text(m + x_off + 4, pdf.y - 9, _trunc(str(val), max_chars), size=8)
        pdf.line(m, pdf.y - 13, m + content_w, pdf.y - 13)
        pdf.y -= 15

    if totals:
        if pdf.y < 90:
            pdf._new_page()
            draw_header()
        pdf.y -= 10
        for label, val in totals:
            pdf.text(m + 330, pdf.y, f"{label}:", size=9, bold=True)
            pdf.text(m + 430, pdf.y, val, size=9, bold=True)
            pdf.y -= pdf.LINE_H

    if footer_notes:
        pdf.y -= 16
        for note in footer_notes:
            if pdf.y < 50:
                pdf._new_page()
                draw_header()
            pdf.text(m, pdf.y, _trunc(note, 100), size=8)
            pdf.y -= 12

    return pdf.finalize_bytes()
