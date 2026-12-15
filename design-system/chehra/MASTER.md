# Design System Master File

> **LOGIC:** Check page-specific overrides under `design-system/chehra/pages/` if present; otherwise follow these global Chehra design rules.

- **Project:** Chehra Desktop Workstation
- **Stage:** 06 — Professional UX Design System

**Design Dials:** Variance 5/10 (Balanced / Modern) | Motion 3/10 (Subtle, `prefers-reduced-motion` compliant) | Density 8/10 (Studio Workstation)

---

## Global Rules

### 1. Offline-First & CSP Constraints

- **No remote font or stylesheet imports:** Tauri CSP enforces `default-src 'self'; style-src 'self'; connect-src ipc: http://ipc.localhost`. All styles live in local CSS files; typography uses self-contained system UI and monospace stacks.
- **No mock rendered face in production:** 3D viewport and identity slots use geometric rigs, pose-bin indicators, and vector symbols—never unconsented or fabricated face photography.
- **No sample data outside the explicit preview:** identities, pose bins, jobs, timeline and masks appear only in the labelled "Design Preview Session" (persistent banner, closable). Registry counts and rows are generated from `registry/models.json`, never hand-typed.
- **No placeholder controls:** Every interactive control executes a real UI/IPC action or is visibly `disabled` with an explicit reason.

### 2. Accessible Dual-Theme Color Tokens

All normal text enforces WCAG 2.2 AA contrast **>= 4.5:1**; UI component boundaries, icons, and focus rings enforce **>= 3:1** in both Dark and Light themes.

#### Dark Theme (`[data-theme="dark"]`, default)

| Token | Hex | Role |
|---|---|---|
| `--bg-canvas` | `#0B0E14` | Application shell canvas |
| `--bg-surface` | `#111620` | Panels, navigation rail, cards |
| `--bg-surface-elevated` | `#18202E` | Modals, command palette, active controls |
| `--bg-surface-muted` | `#151B26` | Inset tracks, table headers, skeletons |
| `--text-primary` | `#F3F6FA` | Primary ink (>= 13:1 on elevated) |
| `--text-secondary` | `#B4C0D0` | Secondary labels (>= 8:1 on elevated) |
| `--text-muted` | `#91A1B7` | Captions and metadata (>= 5.7:1 on elevated) |
| `--accent-primary` | `#38BDF8` | Primary selection & active studio action |
| `--on-accent-primary` | `#06131F` | Ink on primary accent (>= 9.5:1) |
| `--accent-secondary` | `#2DD4BF` | Genuine observation & protected region marker |
| `--on-accent-secondary` | `#051B18` | Ink on secondary accent (>= 10:1) |
| `--border-subtle` | `#2A3446` | Panel and card dividers |
| `--border-strong` | `#64748B` | Control boundaries and input outlines |
| `--focus-ring` | `#7DD3FC` | Keyboard focus indicator |

#### Light Theme (`[data-theme="light"]`)

| Token | Hex | Role |
|---|---|---|
| `--bg-canvas` | `#F4F6F9` | Application shell canvas |
| `--bg-surface` | `#FFFFFF` | Panels, navigation rail, cards |
| `--bg-surface-elevated` | `#FFFFFF` | Modals, command palette, popovers |
| `--bg-surface-muted` | `#EAEFF5` | Inset tracks, table headers, skeletons |
| `--text-primary` | `#0F172A` | Primary ink (>= 15:1) |
| `--text-secondary` | `#334155` | Secondary labels (>= 8.8:1) |
| `--text-muted` | `#475569` | Captions and metadata (>= 6.4:1) |
| `--accent-primary` | `#0369A1` | Primary selection & studio action |
| `--on-accent-primary` | `#FFFFFF` | Ink on primary accent (>= 5.9:1) |
| `--accent-secondary` | `#0F766E` | Genuine observation & protected region marker |
| `--on-accent-secondary` | `#FFFFFF` | Ink on secondary accent (>= 5.4:1) |
| `--border-subtle` | `#CBD5E1` | Panel and card dividers |
| `--border-strong` | `#64748B` | Control boundaries and input outlines |
| `--focus-ring` | `#0369A1` | Keyboard focus indicator |

#### Semantic Provenance & Status Tokens

- **Original / Approved / Verified:** emerald/teal semantic status (`--status-success-*`)
- **Synthetic / Inferred:** violet semantic status (`--status-synthetic-*`) — always visually distinct from genuine observations
- **Quarantined / Review / Caution:** amber semantic status (`--status-warning-*`)
- **Rejected / Error / Destructive:** red semantic status (`--status-danger-*`)

### 3. Typography & Rhythm

- **UI Sans:** `system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif`
- **Tabular Mono:** `"Cascadia Code", "JetBrains Mono", Consolas, "Courier New", monospace` with `font-variant-numeric: tabular-nums` for frame counters, SHA-256 prefixes, coordinates, VRAM metrics, and keyboard shortcuts.
- **Scale:** `rem`-based scale (`0.75rem` / `0.8125rem` / `0.875rem` / `1rem` / `1.25rem` / `1.5rem`) so 4K DPI scaling and browser/OS font zoom scale proportionally without clipping.
- **Spacing Grid:** 4px / 8px rhythm (`--space-1: 0.25rem` through `--space-8: 2rem`), supporting `compact` (studio dense) and `comfortable` density modes.

### 4. Keyboard & Accessibility Contract

- Visible `:focus-visible` ring (`2px solid var(--focus-ring)` + `2px` offset) on every interactive control, never obscured by sticky headers (`scroll-padding-top`).
- Command Palette (`Ctrl+K` or `/`), Shortcuts Help (`?`), Theme Toggle (`Alt+T`), and numbered workspace navigation (`Alt+1`..`Alt+9`).
- Native `<button>`, `<input>`, `<select>`, `<label>`, ARIA tabs (`ArrowLeft`/`ArrowRight`/`Home`/`End`), modal focus trapping with return-to-trigger restoration, and `aria-live="polite"` status announcements.
- `prefers-reduced-motion: reduce` disables transitions and animations cleanly.
