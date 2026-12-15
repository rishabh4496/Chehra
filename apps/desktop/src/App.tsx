import { useCallback, useEffect, useMemo, useState, type ReactElement } from "react";
import { checkProtocolVersion, desktopAvailable, type ProjectStatus } from "./project/api";
import {
  WORKSPACE_VIEWS,
  type DensityMode,
  type NavGroup,
  type ThemeMode,
  type ViewStateMode,
  type WorkspaceViewId,
} from "./design-system/tokens";
import {
  IconBrand,
  IconHelp,
  IconInspector,
  IconSearch,
  IconSidebar,
  IconTheme,
  ViewIcon,
} from "./components/Icons";
import { Badge, Button, Card, EmptyState, ModalDialog } from "./components/Primitives";
import { CommandPalette, type PaletteCommand } from "./components/CommandPalette";
import { OnboardingModal, ShortcutsModal } from "./components/OnboardingModal";
import { ReferencesView } from "./views/ReferencesView";
import { MakeVideoView } from "./views/MakeVideoView";
import { useProjectController } from "./project/useProjectController";
import type { Preferences } from "./project/api";
import { PREVIEW_PROJECT, REGISTRY_COUNTS, type ProjectSummary } from "./data/studioData";
import {
  CatalogView,
  DashboardView,
  DiagnosticsView,
  ExportView,
  FacesetStudioView,
  IdentityLibraryView,
  JobsView,
  MasksView,
  ModelManagerView,
  SettingsView,
  TimelineView,
  Viewport3DView,
  type WorkspaceSharedProps,
} from "./views/WorkspaceViews";

const VIEW_GROUPS: NavGroup[] = ["Start", "Tools", "System"];

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target.isContentEditable;
}

export function App() {
  const [activeView, setActiveView] = useState<WorkspaceViewId>("studio");
  const [theme, setTheme] = useState<ThemeMode>("dark");
  const [density, setDensity] = useState<DensityMode>("studio");
  const [reducedMotion, setReducedMotion] = useState(false);
  const [railCollapsed, setRailCollapsed] = useState(false);
  // Developer-oriented inspector starts hidden; Alt+I or the header toggle opens it.
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [previewProject, setPreviewProject] = useState<ProjectSummary | null>(null);
  const [viewState, setViewState] = useState<ViewStateMode>("normal");
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [onboardingOpen, setOnboardingOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [announcement, setAnnouncement] = useState("Chehra workspace ready. Fresh session empty.");
  const [protocolStatus, setProtocolStatus] = useState("Ready to verify local supervisor protocol.");
  const [protocolBusy, setProtocolBusy] = useState(false);

  const applyPreferences = useCallback((prefs: Preferences) => {
    setTheme(prefs.theme);
    setDensity(prefs.density);
    setReducedMotion(prefs.reduced_motion);
  }, []);
  const projects = useProjectController({
    theme,
    density,
    reducedMotion,
    onPreferences: applyPreferences,
    onAnnounce: setAnnouncement,
  });
  const activeProject: ProjectSummary | null = projects.project
    ? {
        id: projects.project.project_id,
        name: projects.project.name,
        updatedAt: projects.project.dirty ? "unsaved" : "saved",
        identities: 0,
        targetFps: 24,
        path: projects.project.path,
      }
    : previewProject;

  useEffect(() => {
    const root = document.documentElement;
    root.setAttribute("data-theme", theme);
    root.setAttribute("data-density", density);
    root.setAttribute("data-reduced-motion", reducedMotion ? "true" : "false");
  }, [theme, density, reducedMotion]);

  const navigate = useCallback((view: WorkspaceViewId) => {
    setActiveView(view);
    setViewState("normal");
    const spec = WORKSPACE_VIEWS.find((v) => v.id === view);
    if (spec) setAnnouncement(`Navigated to ${spec.label}`);
  }, []);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => {
      const next = prev === "dark" ? "light" : "dark";
      setAnnouncement(`Switched to ${next} theme`);
      return next;
    });
  }, []);

  const checkProtocol = useCallback(async () => {
    setProtocolBusy(true);
    setProtocolStatus("Checking local supervisor protocol…");
    try {
      if (!desktopAvailable()) {
        setProtocolStatus(
          "Browser design preview active (Tauri IPC or Pinokio local bridge required)."
        );
        return;
      }
      const version = await checkProtocolVersion();
      setProtocolStatus(`Local protocol version ${version} verified.`);
    } catch {
      setProtocolStatus("Local protocol check failed.");
    } finally {
      setProtocolBusy(false);
    }
  }, []);

  const commands: PaletteCommand[] = useMemo(
    () => [
      ...WORKSPACE_VIEWS.map((view) => ({
        id: `nav-${view.id}`,
        label: `Go to ${view.label}`,
        category: view.group,
        shortcut: view.shortcut,
        keywords: `${view.label} ${view.summary}`,
        run: () => navigate(view.id),
      })),
      {
        id: "action-toggle-theme",
        label: `Switch to ${theme === "dark" ? "Light" : "Dark"} Theme`,
        category: "Theme",
        shortcut: "Alt+T",
        keywords: "dark light theme contrast appearance",
        run: toggleTheme,
      },
      {
        id: "action-toggle-density",
        label: `Switch to ${density === "studio" ? "Compact" : "Studio"} Density`,
        category: "Layout",
        keywords: "compact studio spacing density",
        run: () => setDensity((d) => (d === "studio" ? "compact" : "studio")),
      },
      {
        id: "action-onboarding",
        label: "Open Onboarding Guide",
        category: "Help",
        keywords: "welcome onboarding tour consent",
        run: () => setOnboardingOpen(true),
      },
      {
        id: "action-shortcuts",
        label: "Show Keyboard Shortcuts",
        category: "Help",
        shortcut: "?",
        keywords: "keyboard shortcuts hotkeys help",
        run: () => setShortcutsOpen(true),
      },
      {
        id: "action-load-preview",
        label: "Load Design Preview Session",
        category: "Project",
        keywords: "preview project load demo",
        run: () => {
          if (projects.project) return;
          setPreviewProject(PREVIEW_PROJECT);
          setViewState("normal");
          setAnnouncement("Loaded design preview session.");
        },
      },
    ],
    [theme, density, navigate, toggleTheme]
  );

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((open) => !open);
        return;
      }

      if (event.altKey) {
        const key = event.key.toLowerCase();
        const numMap: Record<string, WorkspaceViewId> = {
          "1": "dashboard",
          "2": "identities",
          "3": "faceset",
          "4": "viewport",
          "5": "timeline",
          "6": "masks",
          "7": "models",
          "8": "jobs",
          "9": "diagnostics",
          "0": "export",
          m: "studio",
          s: "settings",
          c: "catalog",
        };
        if (numMap[key]) {
          event.preventDefault();
          navigate(numMap[key]);
          return;
        }
        if (key === "t") {
          event.preventDefault();
          toggleTheme();
          return;
        }
        if (key === "b") {
          event.preventDefault();
          setRailCollapsed((c) => !c);
          return;
        }
        if (key === "i") {
          event.preventDefault();
          setInspectorOpen((o) => !o);
          return;
        }
      }

      if (isEditableTarget(event.target)) return;

      if (event.key === "/") {
        event.preventDefault();
        setPaletteOpen(true);
      } else if (event.key === "?") {
        event.preventDefault();
        setShortcutsOpen(true);
      }
    }

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [navigate, toggleTheme]);

  const currentSpec = WORKSPACE_VIEWS.find((v) => v.id === activeView) ?? WORKSPACE_VIEWS[0];

  const sharedProps: WorkspaceSharedProps = {
    activeProject,
    projects,
    onSelectProject: (proj) => {
      if (proj === null && projects.project) {
        void projects.requestClose();
        return;
      }
      if (projects.project) return;
      setPreviewProject(proj);
      setAnnouncement(proj ? `Opened project ${proj.name}` : "Closed active project.");
    },
    onNavigate: navigate,
    onAnnounce: setAnnouncement,
    protocolStatus,
    protocolBusy,
    onCheckProtocol: checkProtocol,
    theme,
    onSetTheme: setTheme,
    density,
    onSetDensity: setDensity,
    reducedMotion,
    onSetReducedMotion: setReducedMotion,
    viewState,
    onSetViewState: setViewState,
    onOpenOnboarding: () => setOnboardingOpen(true),
    onOpenPalette: () => setPaletteOpen(true),
  };

  const isPreview = activeProject?.id === PREVIEW_PROJECT.id;

  // Sample data is shown only in the explicit design preview; real projects use live worker views.
  function sampleOnly(label: string, node: ReactElement) {
    if (isPreview) return node;
    return (
      <EmptyState
        title={activeProject ? `No ${label} yet` : "No project open"}
        body={
          activeProject
            ? `${activeProject.name} has no ${label} yet. This view fills in as later pipeline stages land.`
            : `Open a project to see ${label}. Sample data appears only in the design preview session.`
        }
        action={
          <Button variant="primary" onClick={() => navigate("studio")}>
            Go to Make a Video
          </Button>
        }
      />
    );
  }

  function renderActiveView() {
    switch (activeView) {
      case "studio":
        return <MakeVideoView {...sharedProps} />;
      case "dashboard":
        return <DashboardView {...sharedProps} />;
      case "identities":
        return projects.project
          ? <IdentityLibraryView {...sharedProps} />
          : sampleOnly("identities", <IdentityLibraryView {...sharedProps} />);
      case "faceset":
        return projects.project
          ? <ReferencesView key={projects.project.project_id} onProject={projects.updateProjectStatus} onDone={() => navigate("studio")} />
          : sampleOnly("faceset bins", <FacesetStudioView {...sharedProps} />);
      case "viewport":
        return <Viewport3DView {...sharedProps} />;
      case "timeline":
        return projects.project
          ? <TimelineView {...sharedProps} />
          : sampleOnly("timeline media", <TimelineView {...sharedProps} />);
      case "masks":
        return projects.project
          ? <MasksView {...sharedProps} />
          : sampleOnly("protection masks", <MasksView {...sharedProps} />);
      case "models":
        return <ModelManagerView {...sharedProps} />;
      case "jobs":
        return projects.project
          ? <JobsView onAnnounce={setAnnouncement} live={true} />
          : sampleOnly("jobs", <JobsView onAnnounce={setAnnouncement} />);
      case "diagnostics":
        return <DiagnosticsView {...sharedProps} />;
      case "export":
        return <ExportView {...sharedProps} />;
      case "settings":
        return <SettingsView {...sharedProps} />;
      case "catalog":
        return <CatalogView {...sharedProps} />;
    }
  }

  return (
    <div className="app-shell">
      <a href="#main-content" className="skip-link">
        Skip to main workspace
      </a>

      <header className="topbar">
        <div className="topbar-group">
          <Button
            variant="ghost"
            size="sm"
            aria-label={railCollapsed ? "Expand navigation rail" : "Collapse navigation rail"}
            aria-expanded={!railCollapsed}
            onClick={() => setRailCollapsed((c) => !c)}
          >
            <IconSidebar />
          </Button>
          <span className="brand-mark">
            <span className="brand-glyph">
              <IconBrand size={15} />
            </span>
            <span>Chehra</span>
          </span>
          <Badge tone="info">Mesh-Texture Studio</Badge>
          <Badge tone={activeProject ? "success" : "neutral"}>
            {activeProject ? activeProject.name : "No Project Open"}
          </Badge>
        </div>

        <div className="topbar-group">
          <Button size="sm" onClick={() => setPaletteOpen(true)}>
            <IconSearch size={14} />
            <span>Commands</span>
            <kbd className="kbd">Ctrl+K</kbd>
          </Button>
          <Button
            size="sm"
            aria-pressed={theme === "light"}
            aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
            onClick={toggleTheme}
          >
            <IconTheme size={14} />
            <span>{theme === "dark" ? "Dark" : "Light"}</span>
          </Button>
          <Button size="sm" onClick={() => setOnboardingOpen(true)}>
            Onboarding
          </Button>
          <Button
            size="sm"
            aria-label="Keyboard shortcuts"
            onClick={() => setShortcutsOpen(true)}
          >
            <IconHelp size={14} />
          </Button>
          <Button
            variant="ghost"
            size="sm"
            aria-label={inspectorOpen ? "Hide inspector rail" : "Show inspector rail"}
            aria-expanded={inspectorOpen}
            onClick={() => setInspectorOpen((o) => !o)}
          >
            <IconInspector />
          </Button>
        </div>
      </header>

      <div
        className="workspace-grid"
        data-rail-collapsed={railCollapsed}
        data-inspector-open={inspectorOpen}
      >
        <nav className="nav-rail" aria-label="Workspace navigation">
          {VIEW_GROUPS.map((group) => (
            <div key={group}>
              {!railCollapsed && <div className="nav-group-label">{group}</div>}
              <ul className="nav-list">
                {WORKSPACE_VIEWS.filter((v) => v.group === group).map((view) => (
                  <li key={view.id}>
                    <button
                      type="button"
                      className="nav-btn"
                      aria-current={activeView === view.id ? "page" : undefined}
                      aria-label={view.label}
                      title={railCollapsed ? `${view.label} (${view.shortcut})` : undefined}
                      onClick={() => navigate(view.id)}
                    >
                      <span className="nav-btn-lead">
                        <ViewIcon id={view.id} />
                        {!railCollapsed && <span className="nav-btn-label">{view.label}</span>}
                      </span>
                      {!railCollapsed && <kbd className="kbd">{view.shortcut}</kbd>}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>

        <main id="main-content" className="main-stage" tabIndex={-1}>
          <header className="stage-header">
            <div>
              <h1 className="stage-title">{currentSpec.label}</h1>
              <p className="stage-subtitle">{currentSpec.summary}</p>
            </div>
            <div className="stage-actions">
              <Badge tone="success">Offline Core</Badge>
              <Badge tone="info">{density === "compact" ? "Compact" : "Studio"} Density</Badge>
            </div>
          </header>

          {isPreview && (
            <div className="alert" role="status">
              <span>
                <strong>Design preview:</strong> identities, faceset bins, jobs, timeline and masks
                shown here are sample data, not a real project. Nothing is saved.
              </span>
              <Button size="sm" onClick={() => setPreviewProject(null)}>
                Close Preview
              </Button>
            </div>
          )}
          {renderActiveView()}

          <div className="sr-only" role="status" aria-live="polite">
            {announcement}
          </div>
        </main>

        {inspectorOpen && (
          <aside className="inspector-rail" aria-label="Session Inspector">
            <Card
              title="Session Inspector"
              description="Live theme, safety policy, and quick jumps."
            >
              <div className="stack-sm">
                <div className="row-wrap" style={{ justifyContent: "space-between" }}>
                  <span className="field-label">Theme</span>
                  <Badge tone="info">{theme.toUpperCase()}</Badge>
                </div>
                <div className="row-wrap" style={{ justifyContent: "space-between" }}>
                  <span className="field-label">Network Policy</span>
                  <Badge tone="success">Offline Default</Badge>
                </div>
                <div className="row-wrap" style={{ justifyContent: "space-between" }}>
                  <span className="field-label">Registry Allowlist</span>
                  <Badge tone="warning">
                    {REGISTRY_COUNTS.approved} Approved / {REGISTRY_COUNTS.quarantined} Quarantined / {REGISTRY_COUNTS.rejected} Rejected
                  </Badge>
                </div>
              </div>
              <Button size="sm" onClick={() => navigate("catalog")}>
                Inspect Design System Catalog
              </Button>
              <Button size="sm" onClick={() => setShortcutsOpen(true)}>
                View Keyboard Shortcuts (?)
              </Button>
            </Card>

            <Card
              title="Visual Hierarchy & Safety"
              description="Consistent across all 12 workstation modules."
            >
              <ul className="nav-list field-hint" style={{ gap: "0.5rem" }}>
                <li>Teal markers = genuine camera observations / protected pixels.</li>
                <li>Violet markers = synthetic / inferred geometry requiring review.</li>
                <li>Disabled actions display explicit backend stage reasons.</li>
              </ul>
            </Card>
          </aside>
        )}
      </div>

      <CommandPalette
        open={paletteOpen}
        commands={commands}
        onClose={() => setPaletteOpen(false)}
      />
      <OnboardingModal
        open={onboardingOpen}
        onClose={() => setOnboardingOpen(false)}
        onNavigate={navigate}
        onLoadPreview={() => {
          if (projects.project) return;
          setPreviewProject(PREVIEW_PROJECT);
          setViewState("normal");
          setAnnouncement("Loaded design preview session.");
        }}
      />
      <ShortcutsModal open={shortcutsOpen} onClose={() => setShortcutsOpen(false)} />
      <ModalDialog
        open={projects.recovery.length > 0}
        title="Unsaved work found"
        onClose={projects.dismissRecovery}
      >
        <p className="card-desc">
          These projects were not closed cleanly. Recover the unsaved work, or discard it and return to the last
          saved state. Nothing changes until you choose.
        </p>
        <div className="stack-sm">
          {projects.recovery.map((item) => (
            <div key={item.path} className="alert">
              <div className="stack-sm">
                <strong>{item.name}</strong>
                <span className="field-hint mono long-token">{item.path}</span>
              </div>
              <div className="row-wrap">
                <Button
                  size="sm"
                  variant="primary"
                  disabled={projects.busy || Boolean(projects.project)}
                  onClick={() => void projects.open(item.path, "recover")}
                >
                  Recover
                </Button>
                <Button
                  size="sm"
                  variant="danger"
                  disabled={projects.busy || Boolean(projects.project)}
                  onClick={() => void projects.discardRecovery(item.path)}
                >
                  Discard
                </Button>
              </div>
            </div>
          ))}
        </div>
        <div className="row-wrap">
          <Button onClick={projects.dismissRecovery}>Decide Later</Button>
        </div>
      </ModalDialog>
    </div>
  );
}
