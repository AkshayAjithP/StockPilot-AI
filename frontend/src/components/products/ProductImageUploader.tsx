import { useState, type ChangeEvent } from "react";
import { Image as ImageIcon, Trash2, Upload } from "lucide-react";
import { getCsrfToken } from "../../api/client";
import { Alert, Button } from "../ui";

interface ProductImageUploaderProps {
  productId: string;
  hasImage: boolean;
  canWrite: boolean;
  onChanged?: () => void;
}

export function ProductImageUploader({
  productId,
  hasImage,
  canWrite,
  onChanged,
}: ProductImageUploaderProps) {
  const [cacheBust, setCacheBust] = useState(0);
  const [present, setPresent] = useState(hasImage);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const imgSrc = previewUrl || (present ? `/api/v1/products/${productId}/image?v=${cacheBust}` : null);

  async function handleFileSelect(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(null);
    if (file.size > 5 * 1024 * 1024) {
      setError("Image must be 5 MB or smaller.");
      return;
    }
    const localUrl = URL.createObjectURL(file);
    setPreviewUrl(localUrl);
    setBusy(true);
    try {
      const form = new FormData();
      form.append("file", file);
      const csrf = getCsrfToken();
      const resp = await fetch(`/api/v1/products/${productId}/image`, {
        method: "POST",
        credentials: "include",
        headers: csrf ? { "X-CSRF-Token": csrf } : {},
        body: form,
      });
      if (!resp.ok) {
        const body = await resp.json().catch(() => ({}));
        throw new Error(body?.detail || "Failed to upload product image.");
      }
      setPresent(true);
      setCacheBust((n) => n + 1);
      onChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to upload image.");
    } finally {
      URL.revokeObjectURL(localUrl);
      setPreviewUrl(null);
      setBusy(false);
    }
  }

  async function handleRemove() {
    setBusy(true);
    setError(null);
    try {
      const csrf = getCsrfToken();
      const resp = await fetch(`/api/v1/products/${productId}/image`, {
        method: "DELETE",
        credentials: "include",
        headers: csrf ? { "X-CSRF-Token": csrf } : {},
      });
      if (!resp.ok) throw new Error("Failed to remove product image.");
      setPresent(false);
      onChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove image.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2">
      {error ? <Alert variant="danger">{error}</Alert> : null}
      <div className="flex items-center gap-3">
        <div className="w-16 h-16 rounded-md border border-slate-200 bg-slate-50 overflow-hidden flex items-center justify-center shrink-0">
          {imgSrc ? (
            <img src={imgSrc} alt="Product" className="w-full h-full object-cover" />
          ) : (
            <ImageIcon size={20} className="text-slate-400" aria-label="No product image" />
          )}
        </div>
        {canWrite ? (
          <div className="flex items-center gap-2">
            <label className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-md border border-slate-300 bg-white hover:bg-slate-50 cursor-pointer">
              <Upload size={13} />
              <span>{busy ? "Uploading…" : present ? "Replace" : "Upload"}</span>
              <input
                type="file"
                accept="image/png,image/jpeg,image/webp"
                className="sr-only"
                disabled={busy}
                onChange={handleFileSelect}
              />
            </label>
            {present ? (
              <Button size="sm" variant="secondary" disabled={busy} onClick={handleRemove}>
                <Trash2 size={13} /> Remove
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>
    </div>
  );
}
