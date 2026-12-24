import { useEffect, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Download,
  ExternalLink,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import {
  getAiDocumentDownloadUrl,
  getAiDocumentPageUrl,
} from "../../api/ai";
import { Button, Dialog, Input } from "../ui";

export interface PdfViewerDialogProps {
  open: boolean;
  onClose: () => void;
  documentCode: string;
  documentTitle: string;
  version: string;
  pageCount: number;
  initialPage?: number;
}

const ZOOM_STEPS = [75, 100, 125, 150, 200];

export function PdfViewerDialog({
  open,
  onClose,
  documentCode,
  documentTitle,
  version,
  pageCount,
  initialPage = 1,
}: PdfViewerDialogProps) {
  const safeMax = Math.max(pageCount || 1, 1);
  const [page, setPage] = useState(Math.min(Math.max(initialPage, 1), safeMax));
  const [pageInput, setPageInput] = useState(String(Math.min(Math.max(initialPage, 1), safeMax)));
  const [zoom, setZoom] = useState(100);

  useEffect(() => {
    if (open) {
      const clamped = Math.min(Math.max(initialPage || 1, 1), safeMax);
      setPage(clamped);
      setPageInput(String(clamped));
      setZoom(100);
    }
  }, [open, initialPage, safeMax, documentCode]);

  function goToPage(next: number) {
    const clamped = Math.min(Math.max(next, 1), safeMax);
    setPage(clamped);
    setPageInput(String(clamped));
  }

  function handleZoomOut() {
    const prev = [...ZOOM_STEPS].reverse().find((z) => z < zoom);
    if (prev) setZoom(prev);
  }

  function handleZoomIn() {
    const next = ZOOM_STEPS.find((z) => z > zoom);
    if (next) setZoom(next);
  }

  const viewerUrl = getAiDocumentPageUrl(documentCode, page, zoom);
  const downloadUrl = getAiDocumentDownloadUrl(documentCode);
  const openTabUrl = getAiDocumentPageUrl(documentCode, page);

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={`${documentTitle} (${documentCode}, v${version})`}
      description={`Page ${page} of ${safeMax}`}
      size="xl"
    >
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          gap: "0.75rem",
        }}
      >
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            justifyContent: "space-between",
            gap: "0.5rem",
            paddingBottom: "0.5rem",
            borderBottom: "1px solid var(--color-border)",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: "0.4rem" }}>
            <Button
              variant="secondary"
              size="sm"
              aria-label="Previous page"
              disabled={page <= 1}
              onClick={() => goToPage(page - 1)}
            >
              <ChevronLeft size={14} />
            </Button>
            <Input
              aria-label="Page number"
              type="number"
              min={1}
              max={safeMax}
              value={pageInput}
              onChange={(e) => setPageInput(e.target.value)}
              onBlur={() => {
                const parsed = Number.parseInt(pageInput, 10);
                if (Number.isFinite(parsed)) goToPage(parsed);
                else setPageInput(String(page));
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  const parsed = Number.parseInt(pageInput, 10);
                  if (Number.isFinite(parsed)) goToPage(parsed);
                }
              }}
              style={{ width: "64px", textAlign: "center", padding: "0.25rem" }}
            />
            <span style={{ fontSize: "0.82rem", color: "var(--color-text-muted)" }}>
              / {safeMax}
            </span>
            <Button
              variant="secondary"
              size="sm"
              aria-label="Next page"
              disabled={page >= safeMax}
              onClick={() => goToPage(page + 1)}
            >
              <ChevronRight size={14} />
            </Button>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: "0.4rem", flexWrap: "wrap" }}>
            <Button
              variant="secondary"
              size="sm"
              aria-label="Zoom out"
              disabled={zoom <= ZOOM_STEPS[0]}
              onClick={handleZoomOut}
            >
              <ZoomOut size={14} />
            </Button>
            <span
              aria-label="Zoom level"
              style={{
                fontSize: "0.82rem",
                minWidth: "44px",
                textAlign: "center",
                fontVariantNumeric: "tabular-nums",
              }}
            >
              {zoom}%
            </span>
            <Button
              variant="secondary"
              size="sm"
              aria-label="Zoom in"
              disabled={zoom >= ZOOM_STEPS[ZOOM_STEPS.length - 1]}
              onClick={handleZoomIn}
            >
              <ZoomIn size={14} />
            </Button>
            <a
              href={openTabUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="sp-btn sp-btn-secondary"
              style={{ fontSize: "0.8rem", padding: "0.3rem 0.6rem" }}
            >
              <ExternalLink size={13} /> Open tab
            </a>
            <a
              href={downloadUrl}
              download={`${documentCode}.pdf`}
              className="sp-btn sp-btn-primary"
              style={{ fontSize: "0.8rem", padding: "0.3rem 0.65rem" }}
            >
              <Download size={13} /> Download
            </a>
          </div>
        </div>

        <iframe
          key={viewerUrl}
          src={viewerUrl}
          title={`${documentTitle} PDF viewer`}
          style={{
            width: "100%",
            height: "min(70vh, 680px)",
            border: "1px solid var(--color-border)",
            borderRadius: "var(--radius-md, 8px)",
            background: "#f8fafc",
          }}
        />
      </div>
    </Dialog>
  );
}
