# CKA Arena — Design System "SRE Runbook Workbench"

> Visual system authority for **CKA Arena**. Mode: **Operate** (high-focus local Kubernetes CKA exam workbench). Product truth lives in [`PRODUCT.md`](./PRODUCT.md).

---

## 1. Visual World & Principles

**CKA Arena** uses an **SRE Runbook Workbench** aesthetic inspired by technical engineering documentation (`kubernetes.io`, Stripe Docs), developer tools (`Linear`, `Vercel Geist`, `OrbStack`), and native terminals (`Ghostty`, `iTerm2`).

### Core Rules
1. **Daylight Reading + Crisp Dark Terminal (Default) with Carbon Dark Toggle:** Light mode pairs clean paper reading/study surfaces (`#F5F5F4` / `#FFFFFF`, `#111214` charcoal ink) with a permanently crisp matte dark PTY terminal (`#111316`). Users can toggle Pure Neutral Carbon Dark mode (`#09090B` / `#111113`) from the left rail or Command Palette (`⌘K`).
2. **95% Achromatic Discipline:** Monochrome inverted primary actions (`#111214` with `#FFFFFF` ink on light; `#FAFAFA` with `#09090B` ink on dark), zero diagonal shimmer animations, zero neon cyan glow, and zero card-inside-card nesting.
3. **Telemetry-Only Color:** Saturated color appears only where operational state requires instant scanning: PASS/FAIL verification verdicts, cluster node status dots, low-time exam warnings, and coverage gaps.
4. **Crisp Hairline Structure:** Hierarchy relies on `1px` hairline seams, clear typographic scale (`IBM Plex Sans` + `JetBrains Mono` tabular numerals), and generous whitespace (`68–70ch` prose measure).
5. **Single Window Shell:** Left `52px` Navigation Rail (`Arena ⌘1`, `Readiness ⌘2`, `Studio ⌘3`, `Settings ⌘4`, `Study Path ⌘5`, Command Palette `⌘K`, Theme Toggle, Cluster Power, Shortcuts `⌘/`) frames a `46px` Context Topbar and active workbench panes.
6. **Unified Vector Iconography:** Zero emoji icons in UI chrome; all icons use `1.6px`-stroke SVGs from `static/js/icons.js`.

---

## 2. Color Tokens (`light` default & `dark` override)

Defined in [`static/css/tokens.css`](./static/css/tokens.css) under `@layer tokens`:

| Token | Light (Default) | Dark (`[data-theme="dark"]`) | Role |
| :--- | :--- | :--- | :--- |
| `--canvas` | `#F5F5F4` | `#09090B` | Shell rail, Study sidebar, neutral ground |
| `--bay` | `#FFFFFF` | `#111113` | Primary reading panes, cards, topbar |
| `--surface` | `#FAFAF9` | `#18181B` | Subtle secondary wells & callout boxes |
| `--surface-raised` | `#F1F1EF` | `#222226` | Active choice chips, sub-surfaces |
| `--ink` | `#111214` | `#F4F4F5` | Primary ink & headings |
| `--ink-muted` | `#52525B` | `#A1A1AA` | Metadata, descriptions, labels |
| `--ink-faint` | `#71717A` | `#71717A` | Disabled text, subtle indices |
| `--accent` / `--accent-fg` | `#111214` / `#FFFFFF` | `#FAFAFA` / `#09090B` | Primary CTAs, active queue pill, active tab underline |
| `--link` | `#1D4ED8` | `#60A5FA` | External reference links |
| `--terminal-bg` | `#111316` | `#09090B` | Permanently matte dark `xterm.js` terminal bay |
| `--pass` / `--warn` / `--fail` | `#15803D` / `#B45309` / `#B91C1C` | `#4ADE80` / `#FBBF24` / `#F87171` | Telemetry & grading status only |

---

## 3. Typography & Layered CSS Cascade

- **Typefaces:** `IBM Plex Sans` (`400–700`) for UI & Markdown study/task reading; `JetBrains Mono` (`400–700`, `tabular-nums`) for commands, YAML, timers, scores, and `xterm.js`.
- **Layers (`@layer reset, tokens, base, layout, components, views`):**
  - [`static/css/tokens.css`](./static/css/tokens.css)
  - [`static/css/base.css`](./static/css/base.css)
  - [`static/css/layout.css`](./static/css/layout.css)
  - [`static/css/components.css`](./static/css/components.css)
  - [`static/css/views.css`](./static/css/views.css)
