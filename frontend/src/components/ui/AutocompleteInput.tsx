import { useEffect, useId, useMemo, useRef, useState, type InputHTMLAttributes, type KeyboardEvent } from "react";

export interface AutocompleteInputProps
  extends Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange"> {
  value: string;
  onChange: (value: string) => void;
  suggestions: string[];
  maxSuggestions?: number;
  className?: string;
}

/**
 * Reusable free-form text input with keyboard-assisted autocomplete suggestions.
 *
 * Keyboard behavior:
 * - ArrowDown / ArrowUp: navigate suggestions
 * - Enter: accept highlighted suggestion (prevents accidental form submit)
 * - Tab (no modifiers): accept highlighted suggestion, or first suggestion if none
 *   is highlighted, then move focus to the next visible enabled form field
 * - Shift+Tab: close suggestions without selecting and preserve reverse tabbing
 * - Escape: close suggestions without changing value
 * - Tab when no suggestions match: native browser tab behavior untouched
 */
export function AutocompleteInput({
  id,
  value,
  onChange,
  suggestions,
  maxSuggestions = 8,
  className = "sp-input",
  disabled = false,
  onFocus,
  onBlur,
  onKeyDown,
  ...rest
}: AutocompleteInputProps) {
  const autoId = useId();
  const inputId = id ?? autoId;
  const listboxId = `${inputId}-suggestions`;
  const containerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const [isOpen, setIsOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);

  const filtered = useMemo(() => {
    const unique = Array.from(new Set(suggestions.map((s) => s.trim()).filter(Boolean)));
    const q = value.trim().toLowerCase();
    const matches = q
      ? unique.filter((s) => s.toLowerCase().includes(q) && s.toLowerCase() !== q)
      : unique;
    return matches.slice(0, maxSuggestions);
  }, [suggestions, value, maxSuggestions]);

  useEffect(() => {
    setActiveIndex(0);
  }, [value, isOpen]);

  useEffect(() => {
    function handleOutsideClick(event: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    }
    document.addEventListener("mousedown", handleOutsideClick);
    return () => document.removeEventListener("mousedown", handleOutsideClick);
  }, []);

  function focusNextField() {
    const input = inputRef.current;
    if (!input) return;
    const scope = input.closest("form, [role='dialog']") ?? document;
    const allInScope = Array.from(
      scope.querySelectorAll<HTMLElement>(
        'button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])'
      )
    );
    const idx = allInScope.indexOf(input);
    if (idx !== -1) {
      const next = allInScope.slice(idx + 1).find((el) => {
        if (containerRef.current?.contains(el)) return false;
        return window.getComputedStyle(el).display !== "none" && window.getComputedStyle(el).visibility !== "hidden";
      });
      if (next) {
        next.focus();
      }
    }
  }

  function acceptSuggestion(suggestion: string, moveNext: boolean) {
    onChange(suggestion);
    setIsOpen(false);
    if (moveNext) {
      requestAnimationFrame(() => focusNextField());
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    onKeyDown?.(event);
    if (event.defaultPrevented || disabled) return;

    const showList = isOpen && filtered.length > 0;

    if (event.key === "ArrowDown") {
      if (filtered.length > 0) {
        event.preventDefault();
        if (!isOpen) {
          setIsOpen(true);
          setActiveIndex(0);
        } else {
          setActiveIndex((prev) => (prev + 1) % filtered.length);
        }
      }
    } else if (event.key === "ArrowUp") {
      if (showList) {
        event.preventDefault();
        setActiveIndex((prev) => (prev - 1 + filtered.length) % filtered.length);
      }
    } else if (event.key === "Enter") {
      if (showList) {
        const target = filtered[activeIndex];
        if (target) {
          event.preventDefault();
          acceptSuggestion(target, false);
        }
      }
    } else if (event.key === "Tab") {
      if (event.shiftKey || event.ctrlKey || event.metaKey || event.altKey) {
        setIsOpen(false);
        return;
      }
      if (showList) {
        const target = filtered[activeIndex] ?? filtered[0];
        if (target) {
          event.preventDefault();
          acceptSuggestion(target, true);
        }
      } else {
        setIsOpen(false);
      }
    } else if (event.key === "Escape") {
      if (isOpen) {
        event.preventDefault();
        setIsOpen(false);
      }
    }
  }

  const showDropdown = isOpen && !disabled && filtered.length > 0;

  return (
    <div className="sp-combobox" ref={containerRef} style={{ position: "relative", width: "100%" }}>
      <input
        {...rest}
        ref={inputRef}
        id={inputId}
        type={rest.type ?? "text"}
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={showDropdown}
        aria-controls={showDropdown ? listboxId : undefined}
        aria-activedescendant={showDropdown ? `${inputId}-opt-${activeIndex}` : undefined}
        autoComplete="off"
        value={value}
        disabled={disabled}
        className={className}
        onFocus={(e) => {
          setIsOpen(true);
          onFocus?.(e);
        }}
        onBlur={(e) => {
          setIsOpen(false);
          onBlur?.(e);
        }}
        onChange={(e) => {
          onChange(e.target.value);
          setIsOpen(true);
        }}
        onKeyDown={handleKeyDown}
      />

      {showDropdown && (
        <div
          id={listboxId}
          role="listbox"
          className="sp-combobox-popover"
          style={{ maxHeight: 220, overflowY: "auto" }}
        >
          <div className="sp-combobox-list">
            {filtered.map((item, idx) => {
              const active = idx === activeIndex;
              return (
                <button
                  key={item}
                  id={`${inputId}-opt-${idx}`}
                  type="button"
                  role="option"
                  aria-selected={active}
                  className={`sp-combobox-option ${active ? "is-active" : ""}`}
                  onMouseDown={(e) => {
                    // Prevent input blur before selection runs
                    e.preventDefault();
                    acceptSuggestion(item, false);
                  }}
                  onMouseEnter={() => setActiveIndex(idx)}
                >
                  <span>{item}</span>
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
