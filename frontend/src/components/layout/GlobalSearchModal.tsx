import { Search, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiRequest } from "../../api/client";
import { useWarehouseContext } from "../../context/WarehouseContext";

export interface GlobalSearchItem {
  entity_type: string;
  id: string;
  title: string;
  subtitle: string;
  href: string;
}

export interface GlobalSearchResponse {
  query: string;
  groups: Record<string, GlobalSearchItem[]>;
  total: number;
}

export function GlobalSearchModal() {
  const navigate = useNavigate();
  const { selectedCompanyId } = useWarehouseContext();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [data, setData] = useState<GlobalSearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activeIndex, setActiveIndex] = useState(0);
  const reqSeqRef = useRef(0);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((prev) => !prev);
      } else if (e.key === "Escape" && open) {
        setOpen(false);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open]);

  useEffect(() => {
    if (open) {
      setTimeout(() => inputRef.current?.focus(), 0);
    } else {
      setQuery("");
      setData(null);
      setError(null);
      setActiveIndex(0);
    }
  }, [open]);

  useEffect(() => {
    const trimmed = query.trim();
    if (!open || !trimmed) {
      setData(null);
      setError(null);
      setLoading(false);
      return;
    }

    const seq = ++reqSeqRef.current;
    const timer = window.setTimeout(async () => {
      setLoading(true);
      setError(null);
      try {
        const sp = new URLSearchParams({ q: trimmed });
        if (selectedCompanyId) sp.set("company_id", selectedCompanyId);
        const res = await apiRequest<GlobalSearchResponse>(`/api/v1/search?${sp.toString()}`);
        if (reqSeqRef.current !== seq) return;
        setData(res);
        setActiveIndex(0);
      } catch {
        if (reqSeqRef.current !== seq) return;
        setError("Search failed. Please try again.");
      } finally {
        if (reqSeqRef.current === seq) setLoading(false);
      }
    }, 200);

    return () => window.clearTimeout(timer);
  }, [open, query, selectedCompanyId]);

  const flatItems = useMemo(() => {
    if (!data?.groups) return [];
    return Object.values(data.groups).flat();
  }, [data]);

  function handleSelect(item: GlobalSearchItem) {
    setOpen(false);
    navigate(item.href);
  }

  return (
    <>
      <button
        type="button"
        className="sp-global-search"
        aria-label="Global search (Ctrl+K)"
        title="Search (Ctrl+K / Cmd+K)"
        onClick={() => setOpen(true)}
      >
        <Search size={16} strokeWidth={1.75} aria-hidden="true" />
        <span className="sp-search-kbd">⌘K</span>
      </button>

      {open ? (
        <div
          className="sp-search-overlay"
          role="dialog"
          aria-modal="true"
          aria-label="Global search"
          onClick={() => setOpen(false)}
        >
          <div
            className="sp-search-panel"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="sp-search-head">
              <Search size={16} strokeWidth={1.75} aria-hidden="true" />
              <input
                ref={inputRef}
                type="text"
                className="sp-search-field"
                placeholder="Search products, orders, receipts, transfers, users…"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "ArrowDown" && flatItems.length > 0) {
                    e.preventDefault();
                    setActiveIndex((i) => (i + 1) % flatItems.length);
                  } else if (e.key === "ArrowUp" && flatItems.length > 0) {
                    e.preventDefault();
                    setActiveIndex((i) => (i - 1 + flatItems.length) % flatItems.length);
                  } else if (e.key === "Enter" && flatItems[activeIndex]) {
                    e.preventDefault();
                    handleSelect(flatItems[activeIndex]);
                  }
                }}
              />
              <button type="button" className="sp-icon-btn" onClick={() => setOpen(false)} aria-label="Close search">
                <X size={16} strokeWidth={1.75} aria-hidden="true" />
              </button>
            </div>

            <div className="sp-search-results">
              {loading ? (
                <div className="sp-popover-note">Searching…</div>
              ) : error ? (
                <div className="sp-popover-note is-error">{error}</div>
              ) : !query.trim() ? (
                <div className="sp-popover-note">
                  Type to search across StockPilot AI
                </div>
              ) : flatItems.length === 0 ? (
                <div className="sp-popover-note">
                  No results found for &ldquo;{query}&rdquo;
                </div>
              ) : (
                (() => {
                  let runningIdx = 0;
                  return Object.entries(data!.groups).map(([groupName, items]) => (
                    <div key={groupName} className="sp-search-group">
                      <div className="sp-search-group-label">
                        {groupName}
                      </div>
                      {items.map((item) => {
                        const myIdx = runningIdx++;
                        const active = myIdx === activeIndex;
                        return (
                          <button
                            key={`${item.entity_type}-${item.id}`}
                            type="button"
                            className={`sp-search-result ${active ? "is-active" : ""}`}
                            onMouseEnter={() => setActiveIndex(myIdx)}
                            onClick={() => handleSelect(item)}
                          >
                            <span className="sp-search-result-title">{item.title}</span>
                            <span className="sp-search-result-sub">{item.subtitle}</span>
                          </button>
                        );
                      })}
                    </div>
                  ));
                })()
              )}
            </div>
          </div>
        </div>
      ) : null}
    </>
  );
}
