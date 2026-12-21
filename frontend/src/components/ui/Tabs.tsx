import { useId, useRef, type KeyboardEvent, type ReactNode } from "react";

export interface TabItem<T extends string = string> {
  id: T;
  label: string;
  icon?: ReactNode;
  badge?: string | number;
  disabled?: boolean;
}

export interface TabsProps<T extends string = string> {
  items: TabItem<T>[];
  activeId: T;
  onChange: (id: T) => void;
  ariaLabel?: string;
  className?: string;
}

export function Tabs<T extends string = string>({
  items,
  activeId,
  onChange,
  ariaLabel = "Section tabs",
  className = "",
}: TabsProps<T>) {
  const baseId = useId();
  const tabRefs = useRef<(HTMLButtonElement | null)[]>([]);

  function moveFocus(currentIndex: number, direction: 1 | -1) {
    const enabledIndices = items
      .map((item, idx) => (item.disabled ? -1 : idx))
      .filter((idx) => idx !== -1);
    if (enabledIndices.length === 0) return;

    const currentPos = enabledIndices.indexOf(currentIndex);
    const nextPos =
      currentPos === -1
        ? 0
        : (currentPos + direction + enabledIndices.length) % enabledIndices.length;
    const nextIndex = enabledIndices[nextPos];
    const nextItem = items[nextIndex];
    if (nextItem) {
      tabRefs.current[nextIndex]?.focus();
      onChange(nextItem.id);
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    if (event.key === "ArrowRight") {
      event.preventDefault();
      moveFocus(index, 1);
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      moveFocus(index, -1);
    } else if (event.key === "Home") {
      event.preventDefault();
      const firstEnabled = items.findIndex((item) => !item.disabled);
      if (firstEnabled !== -1) {
        tabRefs.current[firstEnabled]?.focus();
        onChange(items[firstEnabled].id);
      }
    } else if (event.key === "End") {
      event.preventDefault();
      for (let i = items.length - 1; i >= 0; i -= 1) {
        if (!items[i].disabled) {
          tabRefs.current[i]?.focus();
          onChange(items[i].id);
          break;
        }
      }
    }
  }

  return (
    <div
      className={["sp-tabs", className].filter(Boolean).join(" ")}
      role="tablist"
      aria-label={ariaLabel}
    >
      {items.map((item, index) => {
        const isSelected = item.id === activeId;
        return (
          <button
            key={item.id}
            ref={(el) => {
              tabRefs.current[index] = el;
            }}
            id={`${baseId}-tab-${item.id}`}
            type="button"
            role="tab"
            aria-selected={isSelected}
            tabIndex={isSelected ? 0 : -1}
            disabled={item.disabled}
            className={["sp-tab", isSelected ? "is-active" : ""].filter(Boolean).join(" ")}
            onClick={() => !item.disabled && onChange(item.id)}
            onKeyDown={(e) => handleKeyDown(e, index)}
          >
            {item.icon && (
              <span className="sp-tab-icon" aria-hidden="true">
                {item.icon}
              </span>
            )}
            <span>{item.label}</span>
            {item.badge !== undefined && (
              <span className="sp-tab-badge">{item.badge}</span>
            )}
          </button>
        );
      })}
    </div>
  );
}
