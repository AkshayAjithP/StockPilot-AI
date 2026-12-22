import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Check, ChevronDown, Search } from "lucide-react";
import { CUSTOM_UNIT_VALUE, isStandardUnit, UNIT_GROUPS } from "../../config/units";

interface FlatOption {
  kind: "unit" | "custom";
  value: string;
  label: string;
  group?: string;
}

interface UnitSelectorProps {
  id: string;
  value: string;
  customValue: string;
  onChange: (selection: string) => void;
  onCustomChange: (value: string) => void;
  hasError?: boolean;
  disabled?: boolean;
}

export function UnitSelector({
  id,
  value,
  customValue,
  onChange,
  onCustomChange,
  hasError = false,
  disabled = false,
}: UnitSelectorProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);
  const optionRefs = useRef<(HTMLButtonElement | null)[]>([]);

  const [isOpen, setIsOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);

  const isCustom = value === CUSTOM_UNIT_VALUE;
  const displayLabel = isCustom
    ? customValue.trim()
      ? `Custom: ${customValue.trim()}`
      : "Custom…"
    : value || "Select a unit";

  const filteredGroups = useMemo(() => {
    const normalized = query.trim().toLowerCase();
    if (!normalized) return UNIT_GROUPS;
    return UNIT_GROUPS.map((group) => ({
      ...group,
      options: group.options.filter(
        (opt) =>
          opt.label.toLowerCase().includes(normalized) ||
          opt.value.toLowerCase().includes(normalized) ||
          group.label.toLowerCase().includes(normalized)
      ),
    })).filter((group) => group.options.length > 0);
  }, [query]);

  const flatOptions = useMemo<FlatOption[]>(() => {
    const list: FlatOption[] = [];
    for (const group of filteredGroups) {
      for (const opt of group.options) {
        list.push({
          kind: "unit",
          value: opt.value,
          label: opt.label,
          group: group.label,
        });
      }
    }
    const trimmedQuery = query.trim();
    list.push({
      kind: "custom",
      value: CUSTOM_UNIT_VALUE,
      label:
        trimmedQuery && !isStandardUnit(trimmedQuery)
          ? `Use custom unit: "${trimmedQuery}"`
          : "Custom…",
    });
    return list;
  }, [filteredGroups, query]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query, isOpen]);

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
    const allInScope = Array.from(
      scope.querySelectorAll<HTMLElement>(
        'button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])'
      )
    );
    const triggerIdx = allInScope.indexOf(trigger);
    if (triggerIdx !== -1) {
      const after = allInScope.slice(triggerIdx + 1).find((el) => {
        if (containerRef.current?.contains(el)) return false;
        return window.getComputedStyle(el).display !== "none" && window.getComputedStyle(el).visibility !== "hidden";
      });
      if (after) {
        after.focus();
        return;
      }
    }
    trigger.focus();
  }

  function selectOption(option: FlatOption, moveFocus: "trigger" | "next" = "trigger") {
    if (option.kind === "custom") {
      onChange(CUSTOM_UNIT_VALUE);
      const trimmed = query.trim();
      if (trimmed && !isStandardUnit(trimmed)) {
        onCustomChange(trimmed);
      }
    } else {
      onChange(option.value);
    }
    setIsOpen(false);
    setQuery("");
    if (moveFocus === "next") {
      requestAnimationFrame(() => focusNextField());
    } else {
      requestAnimationFrame(() => triggerRef.current?.focus());
    }
  }

  function handleTriggerKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
    if (disabled) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp" || event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      setIsOpen(true);
    }
  }

  function handleSearchKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActiveIndex((prev) => Math.min(prev + 1, flatOptions.length - 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveIndex((prev) => Math.max(prev - 1, 0));
    } else if (event.key === "Enter") {
      event.preventDefault();
      const target = flatOptions[activeIndex];
      if (target) selectOption(target, "trigger");
    } else if (event.key === "Tab") {
      if (event.shiftKey || event.ctrlKey || event.metaKey || event.altKey) {
        setIsOpen(false);
        setQuery("");
        triggerRef.current?.focus();
        return;
      }
      const target = flatOptions[activeIndex] ?? flatOptions[0];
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

  let runningIndex = -1;

  return (
    <div className="sp-combobox" ref={containerRef}>
      <button
        ref={triggerRef}
        id={id}
        type="button"
        role="combobox"
        aria-haspopup="listbox"
        aria-expanded={isOpen}
        aria-controls={`${id}-listbox`}
        aria-invalid={hasError && !isCustom}
        className={`sp-input sp-combobox-trigger ${hasError && !isCustom ? "sp-input-error" : ""}`}
        onClick={() => !disabled && setIsOpen((prev) => !prev)}
        onKeyDown={handleTriggerKeyDown}
        disabled={disabled}
      >
        <span className="sp-combobox-value">{displayLabel}</span>
        <ChevronDown
          size={16}
          className={`sp-combobox-chevron ${isOpen ? "is-open" : ""}`}
          aria-hidden="true"
        />
      </button>

      {isOpen && (
        <div className="sp-combobox-popover">
          <div className="sp-combobox-search-wrap">
            <Search size={14} className="sp-combobox-search-icon" aria-hidden="true" />
            <input
              ref={searchInputRef}
              type="text"
              aria-label="Search units of measurement"
              aria-activedescendant={flatOptions[activeIndex] ? `${id}-option-${activeIndex}` : undefined}
              placeholder="Search unit or abbreviation (e.g. kg, Litre, Box)…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={handleSearchKeyDown}
              className="sp-combobox-search"
            />
          </div>

          <div
            id={`${id}-listbox`}
            role="listbox"
            aria-label="Units of measurement"
            className="sp-combobox-list"
          >
            {filteredGroups.map((group) => (
              <div key={group.label} role="group" aria-label={group.label}>
                <div className="sp-combobox-group-label">{group.label}</div>
                {group.options.map((opt) => {
                  runningIndex += 1;
                  const idx = runningIndex;
                  const selected = !isCustom && value === opt.value;
                  const active = activeIndex === idx;
                  return (
                    <button
                      key={opt.value}
                      id={`${id}-option-${idx}`}
                      ref={(el) => {
                        optionRefs.current[idx] = el;
                      }}
                      type="button"
                      role="option"
                      aria-selected={selected}
                      className={`sp-combobox-option ${active ? "is-active" : ""} ${selected ? "is-selected" : ""}`}
                      onMouseEnter={() => setActiveIndex(idx)}
                      onClick={() =>
                        selectOption({
                          kind: "unit",
                          value: opt.value,
                          label: opt.label,
                          group: group.label,
                        })
                      }
                    >
                      <span>{opt.label}</span>
                      {selected && <Check size={14} aria-hidden="true" />}
                    </button>
                  );
                })}
              </div>
            ))}

            {filteredGroups.length === 0 && (
              <div className="sp-combobox-empty">No matching standard units found.</div>
            )}

            {(() => {
              runningIndex += 1;
              const idx = runningIndex;
              const customOpt = flatOptions[idx];
              const active = activeIndex === idx;
              return (
                <div className="sp-combobox-custom-section">
                  <button
                    id={`${id}-option-${idx}`}
                    ref={(el) => {
                      optionRefs.current[idx] = el;
                    }}
                    type="button"
                    role="option"
                    aria-selected={isCustom}
                    className={`sp-combobox-option sp-combobox-custom-opt ${active ? "is-active" : ""} ${isCustom ? "is-selected" : ""}`}
                    onMouseEnter={() => setActiveIndex(idx)}
                    onClick={() => selectOption(customOpt)}
                  >
                    <span>{customOpt.label}</span>
                    {isCustom && <Check size={14} aria-hidden="true" />}
                  </button>
                </div>
              );
            })()}
          </div>
        </div>
      )}

      {isCustom && (
        <input
          id={`${id}-custom`}
          name="unit_of_measure_custom"
          type="text"
          aria-label="Custom unit of measurement"
          value={customValue}
          onChange={(e) => onCustomChange(e.target.value)}
          placeholder="Enter custom unit (e.g. Crate, Drum)"
          className={`sp-input ${hasError ? "sp-input-error" : ""}`}
          style={{ marginTop: 6 }}
          disabled={disabled}
        />
      )}
    </div>
  );
}
