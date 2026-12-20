---
description: Permanent StockPilot AI UI Design System rules for all frontend development
alwaysApply: true
---

# StockPilot AI — UI Design System Rules

All frontend pages, layouts, and components MUST follow [docs/UI_DESIGN_GUIDELINES.md](docs/UI_DESIGN_GUIDELINES.md) unless the Product Owner explicitly approves an exception.

## Mandatory Rules

1. **Use Design Tokens Only**: Never hardcode ad-hoc hex colors, arbitrary spacing, font sizes, or border radii in component styles. Use CSS custom properties defined in `frontend/src/styles/tokens.css`.
2. **Reuse Shared UI Primitives**: Always use components from `frontend/src/components/ui/` (`Button`, `IconButton`, `Input`, `PasswordInput`, `Textarea`, `Select`, `SearchableSelect`, `Checkbox`, `RadioGroup`, `FormField`, `PageHeader`, `Card`, `DataTable`, `FilterBar`, `StatusBadge`, `Dialog`, `ConfirmDialog`, `DropdownMenu`, `Skeleton`, `EmptyState`, `Alert`, `Pagination`). Do not build one-off raw HTML controls or custom tables when a shared component exists.
3. **Form Standards**:
   - Group related fields into logical sections with clear section headings.
   - Display a `*` required indicator on mandatory field labels and `Optional` on optional fields where helpful.
   - Include `FormField` labels, helper text, and accessible inline validation messages (`aria-invalid`, `aria-describedby`).
   - Use `PasswordInput` for password fields so visibility toggles are consistent.
4. **Data Table Standards**:
   - Use `PageHeader`, `FilterBar`, `Card`, and `DataTable` on management pages.
   - Support loading (`Skeleton`), empty (`EmptyState`), error (`Alert`), and pagination (`Pagination`) states consistently.
   - Keep row heights, cell padding, status badges (`StatusBadge`), and aligned action buttons uniform.
5. **Visual & Accessibility Discipline**:
   - Modern enterprise SaaS aesthetic: restrained blue/slate palette, crisp 1px borders, subtle elevation, clean whitespace, and no excessive gradients or decorative clutter.
   - Preserve keyboard navigation, visible `:focus-visible` rings, WCAG-compliant contrast, and responsive layouts (`>= 1024px`, `768px–1023px`, `< 768px`).
6. **Preserve Functional Boundaries**: UI changes must never alter API contracts, authentication, authorization, or business rules.
