# StockPilot AI — UI Design Guidelines

This document defines the permanent UI design system for **StockPilot AI**. Every new page, feature, and refactor must adhere to these guidelines unless the Product Owner explicitly approves an exception.

---

## 1. Visual Design Direction

- **Target aesthetic**: Modern enterprise SaaS — calm, crisp, practical, and trustworthy (inspired by Linear, Stripe Dashboard, and Vercel).
- **Color restraint**: Neutral slate surfaces (`#f8fafc`, `#ffffff`, `#f1f5f9`) paired with restrained Enterprise Blue (`#1d4ed8`) for primary actions and active states, plus semantic green/amber/red for status and feedback.
- **Avoid**: Heavy gradients, gratuitous animations, oversized empty containers, inconsistent border radii, raw unstyled browser controls, and random inline styles.

---

## 2. Design Tokens (`frontend/src/styles/tokens.css`)

All visual values are centralized in `:root` inside `frontend/src/styles/tokens.css`:

- **Colors**:
  - Primary: `--color-primary`, `--color-primary-hover`, `--color-primary-active`, `--color-primary-soft`, `--color-primary-border`, `--color-primary-text`
  - Surfaces & Borders: `--color-bg`, `--color-surface`, `--color-surface-elevated`, `--color-surface-muted`, `--color-surface-hover`, `--color-border`, `--color-border-strong`, `--color-border-subtle`
  - Text Hierarchy: `--color-text`, `--color-text-secondary`, `--color-text-muted`, `--color-text-inverse`
  - Semantic: `--color-success*`, `--color-warning*`, `--color-danger*`, `--color-info*`
- **Typography**:
  - Family: `--font-sans`, `--font-mono`
  - Scale: `--text-xs` (12px), `--text-sm` (13.5px), `--text-base` (14.5px), `--text-md` (15.5px), `--text-lg` (18px), `--text-xl` (21px), `--text-2xl` (26px)
  - Weights: `--font-normal` (400), `--font-medium` (500), `--font-semibold` (600), `--font-bold` (700)
- **Spacing Scale**: `--space-1` (4px) through `--space-12` (48px)
- **Sizing**:
  - Inputs & Controls: `--control-height-sm` (32px), `--control-height-md` (38px), `--control-height-lg` (42px)
  - Buttons: `--btn-height-sm` (32px), `--btn-height-md` (38px), `--btn-height-lg` (42px)
- **Radii**: `--radius-sm` (6px), `--radius-md` (8px), `--radius-lg` (12px), `--radius-xl` (14px), `--radius-full` (9999px)
- **Elevation & Transitions**:
  - Shadows: `--shadow-xs`, `--shadow-sm`, `--shadow-md`, `--shadow-lg`, `--shadow-focus`, `--shadow-focus-danger`
  - Transitions: `--transition-fast` (120ms), `--transition-base` (160ms)
- **Breakpoints** (CSS media queries):
  - Mobile: `<= 767px`
  - Tablet: `768px – 1023px`
  - Desktop: `>= 1024px`

---

## 3. Shared UI Components (`frontend/src/components/ui/`)

| Component | Purpose |
| --- | --- |
| `Button`, `IconButton` | Primary, secondary, ghost, and danger actions (`sm`, `md`, `lg`, loading state) |
| `Input`, `PasswordInput`, `Textarea` | Standardized text entry with error states and built-in password visibility toggle |
| `Select`, `SearchableSelect` | Styled native select and accessible searchable combobox (`UnitSelector` uses this pattern) |
| `Checkbox`, `RadioGroup` | Styled, accessible boolean and single-choice card/inline controls |
| `FormField` | Consistent label, `*` required / `Optional` tag, helper hint, and inline validation error |
| `PageHeader` | Consistent page title, subtitle, optional breadcrumbs, and right-aligned primary actions |
| `Card`, `SectionCard` | Elevated surface containers with optional header, description, and footer |
| `FilterBar` | Unified search input + filter dropdowns toolbar |
| `DataTable` | Standardized table wrapper with consistent headers, row padding, and responsive scroll |
| `StatusBadge` | Semantic pill badges (`success`, `danger`, `warning`, `primary`, `neutral`) |
| `Dialog`, `ConfirmDialog` | Accessible modal dialog with backdrop, Escape-to-close, and confirmation actions |
| `DropdownMenu` | Accessible action menu trigger and popover |
| `Skeleton` | Loading placeholder bars and table skeletons |
| `EmptyState` | Clean zero-data or no-filter-match state with icon, title, description, and CTA |
| `Alert` | Inline `success`, `danger`, `warning`, and `info` banners with optional dismiss |
| `Pagination` | Consistent page navigation and item range summary |

---

## 4. Form & Table Standards

### Forms
1. Include a concise `* Required fields` note at the top when forms contain optional fields.
2. Separate multi-part forms into logical sections (e.g., *Account Identity*, *Role & Scope*, *Warehouse Access*).
3. Never use raw `<input type="password">` without `PasswordInput` visibility controls.
4. Keep grids responsive (2-column on desktop/tablet, 1-column on mobile).

### Data Tables
1. Place `FilterBar` directly above or inside the table `Card`.
2. Right-align row actions (`Details`, `Edit`, `Activate/Deactivate`) with consistent `sm` button sizing.
3. Never show raw unstyled text for loading or empty states — always use `Skeleton` / `Spinner` and `EmptyState`.
