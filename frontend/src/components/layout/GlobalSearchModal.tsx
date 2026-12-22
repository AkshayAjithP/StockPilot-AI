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
        className="sp-icon-btn sp-global-search inline-flex items-center gap-1.5 px-2"
        aria-label="Global search (Ctrl+K)"
        title="Search (Ctrl+K / Cmd+K)"
        onClick={() => setOpen(true)}
      >
        <Search size={16} />
        <span className="hidden md:inline text-[11px] text-slate-500">⌘K</span>
      </button>

      {open ? (
        <div
          className="sp-search-overlay fixed inset-0 z-50 bg-slate-900/40 flex items-start justify-center pt-20 px-4"
          role="dialog"
          aria-modal="true"
          aria-label="Global search"
          onClick={() => setOpen(false)}
        >
          <div
            className="w-full max-w-xl rounded-xl bg-white shadow-2xl border border-slate-200 overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center gap-2 px-3 py-2.5 border-b border-slate-200">
              <Search size={16} className="text-slate-400 shrink-0" />
              <input
                ref={inputRef}
                type="text"
                className="flex-1 text-sm outline-none bg-transparent"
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
              <button type="button" onClick={() => setOpen(false)} aria-label="Close search">
                <X size={16} className="text-slate-400 hover:text-slate-700" />
              </button>
            </div>

            <div className="max-h-96 overflow-y-auto p-2">
              {loading ? (
                <div className="p-4 text-xs text-slate-500 text-center">Searching…</div>
              ) : error ? (
                <div className="p-4 text-xs text-red-600 text-center">{error}</div>
              ) : !query.trim() ? (
                <div className="p-4 text-xs text-slate-500 text-center">
                  Type to search across StockPilot AI
                </div>
              ) : flatItems.length === 0 ? (
                <div className="p-4 text-xs text-slate-500 text-center">
                  No results found for &ldquo;{query}&rdquo;
                </div>
              ) : (
                (() => {
                  let runningIdx = 0;
                  return Object.entries(data!.groups).map(([groupName, items]) => (
                    <div key={groupName} className="mb-2">
                      <div className="px-2 py-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                        {groupName}
                      </div>
                      {items.map((item) => {
                        const myIdx = runningIdx++;
                        const active = myIdx === activeIndex;
                        return (
                          <button
                            key={`${item.entity_type}-${item.id}`}
                            type="button"
                            className={`w-full text-left px-3 py-2 rounded-md text-xs flex items-center justify-between ${
                              active ? "bg-blue-50 text-blue-900" : "hover:bg-slate-50 text-slate-800"
                            }`}
                            onMouseEnter={() => setActiveIndex(myIdx)}
                            onClick={() => handleSelect(item)}
                          >
                            <span className="font-medium truncate">{item.title}</span>
                            <span className="text-[11px] text-slate-500 ml-2 shrink-0">{item.subtitle}</span>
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
