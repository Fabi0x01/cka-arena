# Design System — KubeCraft v4 (CNCF Workbench)

Single source of truth for CKA Arena's product principles, visual tokens, layout shell, and UX patterns. Inspired by `kubernetes.io/docs`, Headlamp, Argo CD, Cilium Hubble, and `k9s`.

## 1. Product Principles

CKA Arena runs in **Operate** surface mode — a high-concentration engineering console for 30–120 minute study sessions:

- **Operational trust:** Clear state hierarchy and deterministic grading make the UI feel like a real cluster control panel, not a gamified slide deck.
- **Frictionless flow:** Zero decorative motion, instant scannability, single-window focus (`Prompt | Terminal`), and keyboard-first shortcuts.
- **State always visible:** Cluster power (`ready` / `off` / `starting` / `degraded` / `daemon_down`), active question queue, timer, and check status stay anchored.
- **100% English:** All UI copy, prompts, hints, feedback, and docs use English to match the CKA exam.
- **Accessibility note:** `prefers-reduced-motion` is respected; full screen-reader auditing is not yet part of the project scope.

## 2. Visual Direction

- **Default theme — Light Blueprint (`[data-theme="light"]`, `cka_theme_v4`):** Daylight CNCF Blueprint Paper (`#F4F6F9` canvas, flat `#FFFFFF` panels, `#EBEEF4` navigation rail, crisp `1px` structural hairlines, single brand accent `#326CE5` Kubernetes Blue).
- **Dark theme — Neutral Carbon Graphite (`[data-theme="dark"]`):** Pure graphite neutrals (`#121417` / `#181B20` / `#15181E`) with zero dark-navy tint.
- **Embedded terminal:** Always matte charcoal (`#11141B`, `k9s`-style) in both themes for consistent contrast and readability.
- **Anti-template discipline:** Sentence case throughout, no gratuitous glow/glass soup, sharp architectural radii (`3px`, `4px`, `6px`, `8px`), and tabular monospace numerals for telemetry and timers.

## 3. Color Tokens (`static/css/tokens.css`)

| Token | Light Blueprint (Default) | Dark Carbon | Role |
| :--- | :--- | :--- | :--- |
| `--canvas` | `#F4F6F9` | `#121417` | Viewport ground |
| `--bay` | `#FFFFFF` | `#181B20` | Primary flat panels |
| `--rail-bg` | `#EBEEF4` | `#15181E` | Left navigation rail |
| `--subnav-bg` | `#F8FAFC` | `#1B1F26` | Sub-headers & toolbars |
| `--surface` | `#F8FAFC` | `#20242B` | Interactive surfaces |
| `--surface-raised` | `#E8EDF4` | `#282D36` | Hover / selected states |
| `--line-subtle` | `#E2E8F0` | `rgba(255, 255, 255, 0.07)` | Table row dividers |
| `--line` | `#CBD5E1` | `rgba(255, 255, 255, 0.12)` | Primary structural hairlines |
| `--ink` | `#0F172A` | `#E8ECF1` | Primary text |
| `--ink-muted` | `#475569` | `#9BA5B4` | Secondary descriptions |
| `--ink-faint` | `#64748B` | `#778294` | Subtle metadata & hints |
| `--accent` / `--accent-hover` | `#326CE5` / `#2456BF` | `#4B83F2` / `#6095F8` | Kubernetes Blue |
| `--sky` | `#0284C7` | `#38BDF8` | Active diagram flow highlights |
| `--pass` | `#0D9468` | `#34D399` | Ready / PASS |
| `--warn` | `#B45309` | `#FBBF24` | Degraded / warnings / high-yield |
| `--fail` | `#C81E1E` | `#F87171` | Failed / destructive |
| `--flag` | `#4338CA` | `#A5B4FC` | Flagged mock exam tasks |
| `--terminal-bg` | `#11141B` | `#11141B` | Matte charcoal PTY terminal |

Semantic Kubernetes Resource Kind badges (`--kind-control-*`, `--kind-workload-*`, `--kind-network-*`, `--kind-storage-*`, `--kind-debug-*`) and YAML/CLI syntax tokens (`--syn-*`) live in [static/css/tokens.css](../static/css/tokens.css).

## 4. Typography & CSS Architecture

- **Display & UI:** `Instrument Sans` (fallback: `IBM Plex Sans`, system sans)
- **Code, CLI, YAML & Telemetry:** `JetBrains Mono` (`tabular-nums`)
- **Zero-build CSS cascade order:**
  ```css
  @layer reset, tokens, base, layout, components, views;
  ```
- **Radii:** `--r-xs: 3px`, `--r-sm: 4px`, `--r-md: 6px`, `--r-lg: 8px`, `--r-pill: 999px`
- **Spacing base:** `4px` (`--sp-1` through `--sp-10`)

## 5. Layout Shell & Responsiveness

- **Left Navigation Rail (`--rail-w: 220px`, collapsed `56px`):** Kubernetes Helm Wheel mark, primary views (`Overview`, `Curriculum`, `Exam Lab`, `Progress`), separator, secondary tools (`Studio`, `Settings`), and footer (`Cluster Power` popover, `⌘K` Command Palette, Theme toggle, Keyboard Shortcuts).
- **Breadcrumb Topbar (`--topbar-h: 44px`):** Shows contextual path (e.g. `cka-arena / curriculum / module-02 / sn-networkpolicies`).
- **Exam Focus Mode (`body.exam-focus-mode`):** Hides the rail during active sessions and replaces the topbar center with live question queue pills, countdown timer, pacing gauge, and `End session`.
- **Responsive breakpoints:**
  - `>= 1100px`: Side-by-side `Task Prompt | PTY Terminal` split cockpit
  - `700–1099px`: Switchable `Question / Terminal` tabs (zero horizontal overflow)
  - `< 860px`: Collapsible rail becomes a mobile drawer
- **Native web primitives:** Modals use `<dialog>` with backdrop dismiss; `+ Shell` and `Cluster Power` menus use `[popover="auto"]`.

## 6. Key UX Patterns

- **Interactive KubeBook (Curriculum):**
  - 6-module syllabus explorer with CNCF weight bar, status/domain filters, and High-Yield badges.
  - Lesson Studio (`46px` sticky lesson bar with 5-step stepper: `Understand`, `Lab`, `Drills`, `Field Sheet`, `Quiz`).
  - **Split-Pane Interactive YAML Dissector (`static/js/syntax.js`):** Line-numbered YAML with clickable numbered markers synchronized to explanation cards.
  - **Animated SVG Whiteboards (`static/js/diagrams.js`):** Play/Pause traffic-flow animations, step timeline, and clickable cluster nodes.
- **Exam Lab Cockpit:**
  - **Automatic Copy-Pills:** Backticked identifiers copy to clipboard on click and return focus to the terminal.
  - **Inline Check Drawer:** Expands directly under the prompt (never covers the terminal) with itemized `PASS`/`FAIL`/`SKIP`/`ERROR` evidence.
  - **Rigid `Check -> Next` cycle:** `Check (⌘↵)` is intercepted before xterm so it works regardless of focus; `Next (⌘⇧↵)` unlocks only at 100% `PASS` or after confirmed Skip.
  - **Zen (`⌘B`) and Native (`⌘\`) modes:** Expand terminal full-screen or collapse it for dual-window OS terminal workflows.
- **Studio Coverage Grid:** Interactive 5x3 `domain x difficulty` heatmap highlighting gaps (< 3 published questions) with one-click generation actions and a live SSE job card.
