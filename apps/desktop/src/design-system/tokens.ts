export type ThemeMode = "dark" | "light";
export type DensityMode = "studio" | "compact";
export type ViewStateMode = "normal" | "empty" | "loading" | "error";

export type WorkspaceViewId =
  | "studio"
  | "dashboard"
  | "identities"
  | "faceset"
  | "viewport"
  | "timeline"
  | "masks"
  | "models"
  | "jobs"
  | "diagnostics"
  | "export"
  | "settings"
  | "catalog";

export type NavGroup = "Start" | "Tools" | "System";

export interface NavItemSpec {
  id: WorkspaceViewId;
  label: string;
  group: NavGroup;
  shortcut: string;
  summary: string;
}

// Order inside "Tools" follows the pipeline: face -> video preview -> render.
export const WORKSPACE_VIEWS: readonly NavItemSpec[] = [
  {
    id: "studio",
    label: "Make a Video",
    group: "Start",
    shortcut: "Alt+M",
    summary: "Step by step: project, face, video, preview, render",
  },
  {
    id: "dashboard",
    label: "Project Dashboard",
    group: "Start",
    shortcut: "Alt+1",
    summary: "Create, open, save and close projects, and manage imported media",
  },
  {
    id: "identities",
    label: "Identity Library",
    group: "Tools",
    shortcut: "Alt+2",
    summary: "Your saved faces (.faceset3d): import, choose the active one, export or delete",
  },
  {
    id: "faceset",
    label: "Faceset Studio",
    group: "Tools",
    shortcut: "Alt+3",
    summary: "Build a new face from photos or video of a consenting person",
  },
  {
    id: "viewport",
    label: "3D Viewport",
    group: "Tools",
    shortcut: "Alt+4",
    summary: "Inspect the active face in 3D: orbit, expressions and render passes",
  },
  {
    id: "timeline",
    label: "Preview",
    group: "Tools",
    shortcut: "Alt+5",
    summary: "Drive the active face with a video and check the result frame by frame",
  },
  {
    id: "masks",
    label: "Masks & Protection",
    group: "Tools",
    shortcut: "Alt+6",
    summary: "Choose face-only or full-head, and protect hands, glasses and other people",
  },
  {
    id: "export",
    label: "Render",
    group: "Tools",
    shortcut: "Alt+0",
    summary: "Save the previewed video as an MP4 or MOV file",
  },
  {
    id: "models",
    label: "Model Manager",
    group: "System",
    shortcut: "Alt+7",
    summary: "Approved, quarantined, and rejected assets from registry/models.json",
  },
  {
    id: "jobs",
    label: "Jobs & Queue",
    group: "System",
    shortcut: "Alt+8",
    summary: "Bounded FIFO worker queue, VRAM budget meter, cancel and CPU downgrade state",
  },
  {
    id: "diagnostics",
    label: "Diagnostics",
    group: "System",
    shortcut: "Alt+9",
    summary: "Hardware probe telemetry, IPC self-test, redacted logs, and support bundle",
  },
  {
    id: "settings",
    label: "Settings",
    group: "System",
    shortcut: "Alt+S",
    summary: "Theme, density, reduced motion, offline lock, quality profile, and cache",
  },
  {
    id: "catalog",
    label: "Component Catalog",
    group: "System",
    shortcut: "Alt+C",
    summary: "Design tokens, WCAG contrast pairs, accessible primitives, and state patterns",
  },
] as const;

export interface ShortcutSpec {
  keys: string;
  action: string;
  scope: string;
}

export const KEYBOARD_SHORTCUTS: readonly ShortcutSpec[] = [
  { keys: "Ctrl+K or /", action: "Open Command Palette", scope: "Global" },
  { keys: "Alt+M", action: "Open Make a Video (step-by-step guide)", scope: "Global" },
  { keys: "Alt+1 .. Alt+9, Alt+0", action: "Switch workspace views", scope: "Global" },
  { keys: "Alt+S / Alt+C", action: "Open Settings / Component Catalog", scope: "Global" },
  { keys: "Alt+T", action: "Toggle Dark / Light theme", scope: "Global" },
  { keys: "Alt+B", action: "Toggle navigation rail", scope: "Global" },
  { keys: "Alt+I", action: "Toggle inspector drawer", scope: "Global" },
  { keys: "?", action: "Open Keyboard Shortcuts dialog", scope: "Global" },
  { keys: "Escape", action: "Close active modal or palette and restore focus", scope: "Dialogs" },
  { keys: "Arrow Keys / Home / End", action: "Navigate tabs or command results", scope: "Focused control" },
  { keys: "Space / J / L", action: "Play/Pause, step back, step forward", scope: "Timeline view" },
  { keys: "Arrow Keys / R", action: "Orbit camera or reset 3D viewport", scope: "3D Viewport" },
] as const;

export const TOKEN_SWATCHES = [
  { name: "--bg-canvas", label: "Canvas", pair: "--text-primary", darkHex: "#0B0E14", lightHex: "#F4F6F9" },
  { name: "--bg-surface", label: "Surface", pair: "--text-primary", darkHex: "#111620", lightHex: "#FFFFFF" },
  { name: "--bg-surface-elevated", label: "Elevated", pair: "--text-secondary", darkHex: "#18202E", lightHex: "#FFFFFF" },
  { name: "--accent-primary", label: "Primary Accent", pair: "--on-accent-primary", darkHex: "#38BDF8", lightHex: "#0369A1" },
  { name: "--accent-secondary", label: "Protected / Genuine", pair: "--on-accent-secondary", darkHex: "#2DD4BF", lightHex: "#0F766E" },
  { name: "--status-synthetic-bg", label: "Synthetic / Inferred", pair: "--status-synthetic-text", darkHex: "#231738", lightHex: "#FAF5FF" },
  { name: "--status-warning-bg", label: "Quarantined / Review", pair: "--status-warning-text", darkHex: "#2B200B", lightHex: "#FFFBEB" },
  { name: "--status-danger-bg", label: "Error / Rejected", pair: "--status-danger-text", darkHex: "#2E1117", lightHex: "#FEF2F2" },
] as const;
