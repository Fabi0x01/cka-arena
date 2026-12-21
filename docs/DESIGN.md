# CKA Arena v3 — Design System "KubePlane"

> Visual and structural authority for **CKA Arena**. Authentic Kubernetes / CNCF engineering console (inspired by Kubernetes.io, Headlamp, ArgoCD, Cilium Hubble, Grafana, and Linear). Dark-first (`cka_theme_v2 = "dark"`) with calibrated Kubernetes.io-style light override. Product truth lives in [`PRODUCT.md`](./PRODUCT.md).

---

## 1. Visual Direction (Anti-AI-Template)

**KubePlane v3** eliminates generic AI-SaaS defaults (no neon mint-teal, no Space Grotesk startup hero, no tracked-out ALL-CAPS eyebrows, no uniform rounded card soup, no middle-dot meta chains, no trailing `→` button arrows). Every border, label, and table rule encodes real Kubernetes structure.

1. **Compact `52px` Engineered Top Bar (`header.app-nav`):** Left-aligned 7-spoke Kubernetes Helm Wheel emblem + `CKA Arena`, primary workspace tabs (`Overview`, `Curriculum`, `Exam Lab`, `Progress`), hairline divider, secondary tools (`Studio`, `Settings`), and right cluster (`Cluster Power` pill, `⌘K`, theme, shortcuts, solid `#326CE5` `New Session`).
2. **Exam Focus Mode (`body.exam-focus-mode`):** Active sessions replace the nav tabs with live question queue pills, countdown timer, pacing gauge, and `End Session`.
3. **Overview Control Plane:** Live **3-Node Kubernetes Cluster Topology Strip** (`controlplane` with `apiserver`, `etcd`, `scheduler` linked to `node01` and `node02` with real `/api/cluster/power` states), paired with a 62/38 split containing the **`kubectl get`-style CNCF Exam Blueprint Table**, hairline-divided **Daily 15-Minute Workout Queue**, **Certification Gate**, and compact **Quick Launch** command rows.
4. **Curriculum Syllabus Explorer ↔ Lesson Studio:**
   - Default **Syllabus Explorer**: recommended-topic strip with crisp `3px` `#326CE5` left accent border, compact single-line filter toolbar, and 6 structured module panels with crisp 2-column technical grids (index, title, subtitle, domain tag, `High-Yield` badge, 5-cell progress bar).
   - **Focused Lesson Studio**: `48px` sticky lesson bar (`Course map`, `Chapters` drawer, connected 5-step stepper in `#326CE5` / `#22C55E`, `Full/Express`, `Test out`, `Dock Terminal`, `Sprint`), `820px` `IBM Plex Sans` reading column (splitting 52/48 with live PTY terminal when docked), and sticky bottom footer.
5. **Exam Lab Launchpad ↔ Split Cockpit:** Clean 2-column engineering workbench (120m Blind Mock spec + 3 mode rows on the left; CNCF weight table + Today's Mission + Free Scratch Terminal on the right). Opening a session or scratch terminal switches cleanly into the matte `#070A0F` terminal cockpit.
6. **Sharp Engineered Geometry:** `3px / 4px / 6px / 8px` radii, flat surfaces, hairline dividers, unified 4-cell `.stat-strip` on Progress Hub, sentence case everywhere.

---

## 2. Color Tokens (`dark` default & `light` override)

Defined in [`static/css/tokens.css`](./static/css/tokens.css) under `@layer tokens`:

| Token | Dark (Default) | Light (`[data-theme="light"]`) | Role |
| :--- | :--- | :--- | :--- |
| `--canvas` | `#0A0D12` | `#F6F8FA` | Viewport ground |
| `--bay` | `#11161F` | `#FFFFFF` | Primary panels, top bar, reading bays |
| `--surface` | `#171E2B` | `#F0F3F7` | Interactive panels, active rows |
| `--surface-raised` | `#1F293B` | `#E5EAF1` | Hover states, popovers, selected rows |
| `--terminal-bg` | `#070A0F` | `#0A0D12` | Matte dark `xterm.js` & YAML/kubectl wells |
| `--ink` | `#EDF2F7` | `#111827` | Primary copy & headings |
| `--ink-muted` | `#94A3B8` | `#4B5563` | Secondary descriptions & metadata |
| `--ink-faint` | `#64748B` | `#6B7280` | Subtle hints & table headers |
| `--accent` / `--accent-fg` | `#326CE5` / `#FFFFFF` | `#326CE5` / `#FFFFFF` | Official Kubernetes Blue |
| `--accent-hover` | `#4C8BF5` | `#2558C4` | Hover state for primary controls |
| `--sky` | `#38BDF8` | `#0284C7` | Telemetry/diagram active flow highlights |
| `--pass` / `--warn` / `--fail` | `#22C55E` / `#F59E0B` / `#EF4444` | `#15803D` / `#B45309` / `#DC2626` | Kubernetes operational states |
| `--flag` | `#818CF8` | `#4F46E5` | Flagged mock exam questions |

---

## 3. Typography & Cascade

- **UI & Display:** `IBM Plex Sans` (`400`, `500`, `600`, `700`) — sentence case everywhere.
- **Code, CLI & Tabular Telemetry:** `JetBrains Mono` (`400`, `500`, `600`, `tabular-nums`).
- **CSS Layer Order:** `@layer reset, tokens, base, layout, components, views;`.
