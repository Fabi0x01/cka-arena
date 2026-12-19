# CKA Arena v2 — Design System "Carbon Control Plane"

> Visual and structural authority for **CKA Arena**. Top-Nav CKA Mastery Studio, dark-first (`cka_theme_v2 = "dark"`), synced with Google Stitch (`.stitch/DESIGN.md`). Product truth lives in [`PRODUCT.md`](./PRODUCT.md).

---

## 1. Architectural Shift (v2 Top-Nav Studio)

v2 eliminates the permanent left sidebar so learning, roadmap scanning, exam execution, and progress review all use 100% of the viewport width.

1. **Glassmorphic `60px` Top Nav (`header.app-nav`):** Brand left, 4 learner pillars centered (`Overview`, `Curriculum`, `Exam Lab`, `Progress`), utility cluster right (`Studio` with quarantine badge, `Cluster Power` popover pill, `Settings`, `⌘K`, Theme, Shortcuts, `+ New Session`).
2. **Exam Focus Morph (`body.exam-focus-mode`):** Active mock/practice sessions replace the center tabs with live question queue pills, countdown timer, pacing gauge, and `End Session`.
3. **2-Mode Curriculum (`#view-study`):** Default **Visual Course Roadmap** (6 modules, 3-column topic cards with 5-stage progress strips, Capstone CTAs) transitions smoothly into a distraction-free **Focused Lesson Studio** (`← Course Map`, slide-over `Chapters` drawer, connected 5-step stepper, `820px` editorial column, optional 52/48 docked PTY terminal).
4. **Full-Width Exam Lab Launchpad:** Idle state hides the dead terminal bay and presents the 120-minute Blind Mock hero, 3 training modes, Today's Mission, and `Open Free Scratch Terminal`.
5. **Tabbed Utility Hubs:** `Progress` (3 tabs), `Studio` (2 tabs), and `Settings` (3 tabs) replace stacked walls of cards with clear focused workspaces.

---

## 2. Color Tokens (`dark` default & `light` override)

Defined in [`static/css/tokens.css`](./static/css/tokens.css) under `@layer tokens`:

| Token | Dark (Default) | Light (`[data-theme="light"]`) | Role |
| :--- | :--- | :--- | :--- |
| `--canvas` | `#090B0E` | `#F5F7FA` | App backdrop, recessed tracks |
| `--bay` | `#0F1218` | `#FFFFFF` | Primary panels, reading bays |
| `--surface` | `#161B23` | `#EFF3F7` | Cards, roadmap tiles, wells |
| `--surface-raised` | `#1D2430` | `#E3E9F0` | Hover states, active chips, popovers |
| `--terminal-bg` | `#07090C` | `#0D1117` | Matte dark `xterm.js` & code blocks |
| `--ink` | `#F1F5F9` | `#0F172A` | Primary headings & copy |
| `--ink-muted` | `#94A3B8` | `#475569` | Secondary prose, metadata |
| `--ink-faint` | `#6E7D91` | `#64748B` | Subtle labels, kbd hints, timestamps |
| `--accent` / `--accent-fg` | `#2DD4BF` / `#051311` | `#0F766E` / `#FFFFFF` | Single Mint-Teal primary accent |
| `--pass` / `--warn` / `--fail` | `#34D399` / `#F59E0B` / `#F43F5E` | `#15803D` / `#B45309` / `#B91C1C` | Operational status only |
| `--flag` | `#A78BFA` | `#6D28D9` | Flagged mock exam questions only |

---

## 3. Typography & Layered CSS

- **Display:** `Space Grotesk` · **Body:** `Plus Jakarta Sans` · **Code & Telemetry:** `JetBrains Mono` (`tabular-nums`).
- **Cascade:** `@layer reset, tokens, base, layout, components, views;` across `tokens.css`, `base.css`, `layout.css`, `components.css`, `views.css`.
- **Banned:** `Inter`, generic serifs, pure `#000000`, neon purple glows, emojis in UI chrome, fabricated stats.
