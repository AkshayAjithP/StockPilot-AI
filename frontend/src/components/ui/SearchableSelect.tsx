import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Check, ChevronDown, Search, X } from "lucide-react";
import { Spinner } from "./Spinner";

export interface SearchableSelectOption {
  value: string;
  label: string;
  description?: string;
  keywords?: string;
  disabled?: boolean;
}

export interface SearchableSelectProps {
  id?: string;
  options: SearchableSelectOption[];
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  searchPlaceholder?: string;
  ariaLabel?: string;
  emptyMessage?: string;
  disabled?: boolean;
  isLoading?: boolean;
  hasError?: boolean;
  allowClear?: boolean;
  className?: string;
}

export function SearchableSelect({
  id,
  options,
  value,
  onChange,
  placeholder = "Select an option",
  searchPlaceholder = "Search…",
  ariaLabel,
  emptyMessage = "No matching options found.",
  disabled = false,
  isLoading = false,
  hasError = false,
  allowClear = false,
  className = "",
}: SearchableSelectProps) {
  const autoId = useId();
  const controlId = id ?? autoId;
  const containerRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);
  const optionRefs = useRef<(HTMLButtonElement | null)[]>([]);

  const [isOpen, setIsOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);

  const selectedOption = useMemo(
    () => options.find((opt) => opt.value === value) ?? null,
    [options, value]
  );

  const filteredOptions = useMemo(() => {
    const normalized = query.trim().toLowerCase();
    if (!normalized) return options;
    return options.filter((opt) => {
      return (
        opt.label.toLowerCase().includes(normalized) ||
        (opt.description?.toLowerCase().includes(normalized) ?? false) ||
        (opt.keywords?.toLowerCase().includes(normalized) ?? false) ||
        opt.value.toLowerCase().includes(normalized)
      );
    });
  }, [options, query]);

  useEffect(() => {
    const firstEnabled = filteredOptions.findIndex((opt) => !opt.disabled);
    setActiveIndex(firstEnabled === -1 ? 0 : firstEnabled);
  }, [query, isOpen, filteredOptions]);

  useEffect(() => {
    function handleOutsideClick(event: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setIsOpen(false);
        setQuery("");
      }
    }
    document.addEventListener("mousedown", handleOutsideClick);
    return () => document.removeEventListener("mousedown", handleOutsideClick);
  }, []);

  useEffect(() => {
    if (isOpen) {
      searchInputRef.current?.focus();
    }
  }, [isOpen]);

  useEffect(() => {
    if (isOpen && optionRefs.current[activeIndex]) {
      optionRefs.current[activeIndex]?.scrollIntoView?.({ block: "nearest" });
    }
  }, [activeIndex, isOpen]);

  function focusNextField() {
    const trigger = triggerRef.current;
    if (!trigger) return;
    const scope = trigger.closest("form, [role='dialog']") ?? document;
    const focusables = Array.from(
      scope.querySelectorAll<HTMLElement>(
        'button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])'
      )
    ).filter((el) => {
      if (containerRef.current?.contains(el)) return false;
      if (el.getAttribute("tabindex") === "-1") return false;
      return window.getComputedStyle(el).display !== "none" && window.getComputedStyle(el).visibility !== "hidden";
    });
    const allInScope = Array.from(
      scope.querySelectorAll<HTMLElement>(
        'button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])'
      )
    );
    const triggerIdx = allInScope.indexOf(trigger);
    if (triggerIdx !== -1) {
      const after = allInScope.slice(triggerIdx + 1).find((el) => focusables.includes(el));
      if (after) {
        after.focus();
        return;
      }
    }
    trigger.focus();
  }

  function selectOption(option: SearchableSelectOption, moveFocus: "trigger" | "next" = "trigger") {
    if (option.disabled) return;
    onChange(option.value);
    setIsOpen(false);
    setQuery("");
    if (moveFocus === "next") {
      requestAnimationFrame(() => focusNextField());
    } else {
      requestAnimationFrame(() => triggerRef.current?.focus());
    }
  }

  function findNextEnabled(start: number, delta: 1 | -1): number {
    if (filteredOptions.length === 0) return -1;
    let idx = start;
    for (let step = 0; step < filteredOptions.length; step += 1) {
      idx = (idx + delta + filteredOptions.length) % filteredOptions.length;
      if (!filteredOptions[idx].disabled) {
        return idx;
      }
    }
    return -1;
  }

  function handleTriggerKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
    if (disabled) return;
    if (
      event.key === "ArrowDown" ||
      event.key === "ArrowUp" ||
      event.key === "Enter" ||
      event.key === " "
    ) {
      event.preventDefault();
      setIsOpen(true);
    } else if (event.key === "Escape" && isOpen) {
      event.preventDefault();
      setIsOpen(false);
      setQuery("");
    }
  }

  function handleSearchKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      const next = findNextEnabled(activeIndex, 1);
      if (next !== -1) setActiveIndex(next);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      const prev = findNextEnabled(activeIndex, -1);
      if (prev !== -1) setActiveIndex(prev);
    } else if (event.key === "Enter") {
      event.preventDefault();
      const target = filteredOptions[activeIndex];
      if (target && !target.disabled) {
        selectOption(target, "trigger");
      }
    } else if (event.key === "Tab") {
      if (event.shiftKey || event.ctrlKey || event.metaKey || event.altKey) {
        setIsOpen(false);
        setQuery("");
        triggerRef.current?.focus();
        return;
      }
      if (isLoading) {
        setIsOpen(false);
        setQuery("");
        return;
      }
      const highlighted = filteredOptions[activeIndex];
      const fallback = filteredOptions.find((opt) => !opt.disabled);
      const target = highlighted && !highlighted.disabled ? highlighted : fallback;
      if (target) {
        event.preventDefault();
        selectOption(target, "next");
      } else {
        setIsOpen(false);
        setQuery("");
      }
    } else if (event.key === "Escape") {
      event.preventDefault();
      setIsOpen(false);
      setQuery("");
      triggerRef.current?.focus();
    }
  }

  return (
    <div
      className={["sp-combobox", "sp-searchable-select", className]
        .filter(Boolean)
        .join(" ")}
      ref={containerRef}
    >
      <div className="sp-searchable-select-control">
        <button
          ref={triggerRef}
          id={controlId}
          type="button"
          role="combobox"
          aria-label={ariaLabel}
          aria-haspopup="listbox"
          aria-expanded={isOpen}
          aria-controls={`${controlId}-listbox`}
          aria-invalid={hasError || undefined}
          className={[
            "sp-input",
            "sp-combobox-trigger",
            allowClear && value ? "sp-searchable-select-has-clear" : "",
            hasError ? "sp-input-error" : "",
          ]
            .filter(Boolean)
            .join(" ")}
          onClick={() => !disabled && setIsOpen((prev) => !prev)}
          onKeyDown={handleTriggerKeyDown}
          disabled={disabled}
        >
          <span
            className={[
              "sp-combobox-value",
              !selectedOption ? "sp-searchable-select-placeholder" : "",
            ]
              .filter(Boolean)
              .join(" ")}
          >
            {isLoading ? "Loading…" : (selectedOption?.label ?? placeholder)}
          </span>
          {isLoading ? (
            <Spinner size={14} />
          ) : (
            <ChevronDown
              size={16}
              className={`sp-combobox-chevron ${isOpen ? "is-open" : ""}`}
              aria-hidden="true"
            />
          )}
        </button>

        {allowClear && value && !disabled && !isLoading && (
          <button
            type="button"
            className="sp-searchable-select-clear"
            aria-label="Clear selection"
            onClick={(e) => {
              e.stopPropagation();
              onChange("");
            }}
          >
            <X size={14} aria-hidden="true" />
          </button>
        )}
      </div>

      {isOpen && (
        <div className="sp-combobox-popover">
          <div className="sp-combobox-search-wrap">
            <Search size={14} className="sp-combobox-search-icon" aria-hidden="true" />
            <input
              ref={searchInputRef}
              type="text"
              aria-label={searchPlaceholder}
              aria-activedescendant={
                filteredOptions[activeIndex] && !filteredOptions[activeIndex].disabled
                  ? `${controlId}-option-${activeIndex}`
                  : undefined
              }
              placeholder={searchPlaceholder}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={handleSearchKeyDown}
              className="sp-combobox-search"
            />
          </div>

          <div
            id={`${controlId}-listbox`}
            role="listbox"
            aria-label={ariaLabel ?? placeholder}
            className="sp-combobox-list"
          >
            {isLoading ? (
              <div className="sp-searchable-select-status">
                <Spinner size={14} />
                <span>Loading options…</span>
              </div>
            ) : filteredOptions.length === 0 ? (
              <div className="sp-combobox-empty">{emptyMessage}</div>
            ) : (
              filteredOptions.map((opt, idx) => {
                const selected = value === opt.value;
                const active = activeIndex === idx;
                return (
                  <button
                    key={opt.value}
                    id={`${controlId}-option-${idx}`}
                    ref={(el) => {
                      optionRefs.current[idx] = el;
                    }}
                    type="button"
                    role="option"
                    aria-selected={selected}
                    disabled={opt.disabled}
                    className={[
                      "sp-combobox-option",
                      "sp-searchable-select-option",
                      active ? "is-active" : "",
                      selected ? "is-selected" : "",
                      opt.disabled ? "is-disabled" : "",
                    ]
                      .filter(Boolean)
                      .join(" ")}
                    onMouseEnter={() => !opt.disabled && setActiveIndex(idx)}
                    onClick={() => selectOption(opt)}
                  >
                    <span className="sp-searchable-select-option-body">
                      <span className="sp-searchable-select-option-label">{opt.label}</span>
                      {opt.description && (
                        <span className="sp-searchable-select-option-desc">
                          {opt.description}
                        </span>
                      )}
                    </span>
                    {selected && <Check size={14} aria-hidden="true" />}
                  </button>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
}
