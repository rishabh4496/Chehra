import { useMemo, useState } from "react";
import {
  TOKEN_SWATCHES,
  type DensityMode,
  type ThemeMode,
  type ViewStateMode,
  type WorkspaceViewId,
} from "../design-system/tokens";
import {
  Badge,
  Button,
  Card,
  DisabledControl,
  EmptyState,
  ErrorState,
  LoadingState,
  ProgressBar,
  SwitchRow,
} from "../components/Primitives";
import { IconShield } from "../components/Icons";
import {
  INITIAL_JOBS,
  MODEL_REGISTRY_SUMMARY,
  PREVIEW_IDENTITIES,
  RECENT_PROJECTS,
  STAGE05_HARDWARE_REF,
  buildPilotPoseBins,
  type JobEntry,
  type PoseBinRecord,
  type ProjectSummary,
} from "../data/studioData";
import { ViewportCanvas, type RenderPassId } from "./ViewportCanvas";

export interface WorkspaceSharedProps {
  activeProject: ProjectSummary | null;
  onSelectProject: (project: ProjectSummary | null) => void;
  onCreateProject: (name: string) => void;
  onNavigate: (view: WorkspaceViewId) => void;
  onAnnounce: (msg: string) => void;
  protocolStatus: string;
  protocolBusy: boolean;
  onCheckProtocol: () => void;
  theme: ThemeMode;
  onSetTheme: (theme: ThemeMode) => void;
  density: DensityMode;
  onSetDensity: (density: DensityMode) => void;
  reducedMotion: boolean;
  onSetReducedMotion: (next: boolean) => void;
  viewState: ViewStateMode;
  onSetViewState: (state: ViewStateMode) => void;
  onOpenOnboarding: () => void;
  onOpenPalette: () => void;
}

function StateToolbar({
  viewState,
  onSetViewState,
  title,
}: {
  viewState: ViewStateMode;
  onSetViewState: (s: ViewStateMode) => void;
  title: string;
}) {
  const states: ViewStateMode[] = ["normal", "empty", "loading", "error"];
  return (
    <div className="row-wrap" role="group" aria-label={`${title} state preview`}>
      <span className="field-hint">State:</span>
      {states.map((mode) => (
        <Button
          key={mode}
          size="sm"
          active={viewState === mode}
          aria-pressed={viewState === mode}
          onClick={() => onSetViewState(mode)}
        >
          {mode[0].toUpperCase() + mode.slice(1)}
        </Button>
      ))}
    </div>
  );
}

/* 1. Project Dashboard */
export function DashboardView(props: WorkspaceSharedProps) {
  const [newName, setNewName] = useState("");
  const [nameError, setNameError] = useState<string | null>(null);

  if (props.viewState === "loading") {
    return (
      <LoadingState
        title="Checking local workspace metadata…"
        detail="Verifying SQLite WAL state and signed model registry without network access."
        onCancel={() => props.onSetViewState("normal")}
      />
    );
  }
  if (props.viewState === "error") {
    return (
      <ErrorState
        title="Project store check interrupted"
        detail="Simulated recovery state: no project state was modified or auto-reopened."
        onRetry={() => {
          props.onSetViewState("normal");
          props.onAnnounce("Recovered project dashboard state.");
        }}
        onDismiss={() => props.onSetViewState("normal")}
      />
    );
  }

  return (
    <div className="stack-md">
      <div className="alert">
        <div className="row-wrap">
          <IconShield />
          <span>
            <strong>Fresh-launch isolation:</strong> Chehra never silently reopens old projects
            or contacts remote servers on startup.
          </span>
        </div>
        <StateToolbar
          viewState={props.viewState}
          onSetViewState={props.onSetViewState}
          title="Dashboard"
        />
      </div>

      {!props.activeProject || props.viewState === "empty" ? (
        <EmptyState
          title="No project open"
          body="Create a new project or explicitly choose a recent session below. Fresh launches always remain empty until you act."
          action={
            <>
              <Button
                variant="primary"
                onClick={() => {
                  props.onSelectProject(RECENT_PROJECTS[0]);
                  props.onSetViewState("normal");
                }}
              >
                Load Design Preview Session
              </Button>
              <Button onClick={props.onOpenOnboarding}>Review Onboarding Guide</Button>
            </>
          }
        />
      ) : (
        <Card
          elevated
          title={`Active Session: ${props.activeProject.name}`}
          description={`Path: ${props.activeProject.path} · Target preview ${props.activeProject.targetFps} FPS`}
          actions={
            <Button size="sm" onClick={() => props.onSelectProject(null)}>
              Close Session
            </Button>
          }
        >
          <div className="row-wrap">
            <Badge tone="success">Explicitly Opened</Badge>
            <Badge tone="info">{props.activeProject.identities} Identities</Badge>
            <Badge tone="neutral">Offline Default</Badge>
          </div>
        </Card>
      )}

      <div className="grid-2col">
        <Card
          title="New Project"
          description="Initialize an isolated project directory without touching prior sessions."
        >
          <form
            className="stack-sm"
            onSubmit={(e) => {
              e.preventDefault();
              const trimmed = newName.trim();
              if (!trimmed) {
                setNameError("Enter a project name before creating a session.");
                return;
              }
              setNameError(null);
              props.onCreateProject(trimmed);
              setNewName("");
            }}
          >
            <div className="field">
              <label htmlFor="new-project-name" className="field-label">
                Project Name
              </label>
              <input
                id="new-project-name"
                className="input"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="e.g., Stage 07 Interview Rig"
                aria-invalid={nameError ? "true" : "false"}
              />
              {nameError && (
                <span className="disabled-note" role="alert">
                  {nameError}
                </span>
              )}
            </div>
            <div className="row-wrap">
              <Button type="submit" variant="primary">
                Create Local Project
              </Button>
              <Button
                disabled={props.protocolBusy}
                onClick={props.onCheckProtocol}
              >
                {props.protocolBusy ? "Checking IPC…" : "Check Local Protocol"}
              </Button>
            </div>
          </form>
          <p className="field-hint" role="status" aria-live="polite">
            {props.protocolStatus}
          </p>
        </Card>

        <Card
          title="Explicit Recent Projects"
          description="Select a project manually to open it; recent entries are never auto-loaded."
        >
          <div className="stack-sm">
            {RECENT_PROJECTS.map((proj) => (
              <div key={proj.id} className="alert">
                <div className="stack-sm">
                  <strong>{proj.name}</strong>
                  <span className="field-hint mono">
                    {proj.path} · {proj.updatedAt}
                  </span>
                </div>
                <Button
                  size="sm"
                  variant={props.activeProject?.id === proj.id ? "secondary" : "default"}
                  onClick={() => props.onSelectProject(proj)}
                >
                  {props.activeProject?.id === proj.id ? "Active" : "Open"}
                </Button>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}

/* 2. Identity Library */
export function IdentityLibraryView(props: WorkspaceSharedProps) {
  const [filter, setFilter] = useState<"all" | "original" | "synthetic" | "review">("all");
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState<string>(PREVIEW_IDENTITIES[0].id);

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    return PREVIEW_IDENTITIES.filter((rec) => {
      if (filter === "original" && rec.sourceKind !== "original") return false;
      if (filter === "synthetic" && rec.sourceKind !== "synthetic") return false;
      if (filter === "review" && rec.consentStatus !== "pending_review") return false;
      if (q && !rec.label.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [filter, search]);

  if (props.viewState === "loading") {
    return (
      <LoadingState
        title="Scanning authorized identity manifests…"
        detail="Verifying SHA-256 original immutability and consent records."
        onCancel={() => props.onSetViewState("normal")}
      />
    );
  }
  if (props.viewState === "error") {
    return (
      <ErrorState
        title="Consent verification failure"
        detail="One reference set lacks an explicit consent hash. Ingestion remains blocked."
        onRetry={() => props.onSetViewState("normal")}
        onDismiss={() => props.onSetViewState("normal")}
      />
    );
  }

  return (
    <div className="stack-md">
      <div className="row-wrap" style={{ justifyContent: "space-between" }}>
        <div className="row-wrap" role="group" aria-label="Identity source filters">
          {(
            [
              ["all", "All"],
              ["original", "Originals"],
              ["synthetic", "Synthetic"],
              ["review", "Needs Review"],
            ] as const
          ).map(([id, label]) => (
            <Button
              key={id}
              size="sm"
              active={filter === id}
              aria-pressed={filter === id}
              onClick={() => setFilter(id)}
            >
              {label}
            </Button>
          ))}
        </div>
        <StateToolbar
          viewState={props.viewState}
          onSetViewState={props.onSetViewState}
          title="Identity Library"
        />
      </div>

      <div className="split-workstation">
        <Card
          title="Registered Identities"
          description="Genuine camera records (teal) stay distinct from synthetic pose expansions (violet)."
          actions={
            <div className="field">
              <label htmlFor="identity-search" className="sr-only">
                Search identities
              </label>
              <input
                id="identity-search"
                type="search"
                className="input"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filter by identity label…"
              />
            </div>
          }
        >
          {props.viewState === "empty" || visible.length === 0 ? (
            <EmptyState
              title="No matching identities"
              body="Clear filters or import authorized camera references once Stage 08 ingestion is connected."
              action={
                <Button
                  size="sm"
                  onClick={() => {
                    setFilter("all");
                    setSearch("");
                    props.onSetViewState("normal");
                  }}
                >
                  Reset Filters
                </Button>
              }
            />
          ) : (
            <div className="grid-cards">
              {visible.map((rec) => (
                <div key={rec.id} className="card card-elevated">
                  <div className="card-header">
                    <h3 className="card-title">{rec.label}</h3>
                    <Badge
                      tone={
                        rec.sourceKind === "original"
                          ? "success"
                          : rec.sourceKind === "synthetic"
                            ? "synthetic"
                            : "warning"
                      }
                    >
                      {rec.sourceKind}
                    </Badge>
                  </div>
                  <div className="row-wrap">
                    <Badge tone={rec.consentStatus === "verified" ? "info" : "warning"}>
                      {rec.consentStatus === "verified" ? "Consent Verified" : "Pending Review"}
                    </Badge>
                    <span className="field-hint mono">
                      Bins {rec.occupiedBins}/{rec.targetBins} · Conf {rec.confidence}
                    </span>
                  </div>
                  <div className="row-wrap">
                    <Button
                      size="sm"
                      active={selectedId === rec.id}
                      onClick={() => {
                        setSelectedId(rec.id);
                        props.onAnnounce(`Selected identity ${rec.label}`);
                      }}
                    >
                      {selectedId === rec.id ? "Selected" : "Inspect"}
                    </Button>
                    <Button size="sm" onClick={() => props.onNavigate("faceset")}>
                      Open in Faceset Studio
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card
          title="Ingestion & Consent Gate"
          description="Immutable original hashes and mixed-identity rejection rules apply before fitting."
        >
          <DisabledControl
            label="Import Reference Folder / Video"
            reason="Unlocked in Stage 08 ingestion worker (requires EXIF & face-match review)."
          />
          <DisabledControl
            label="Delete Original Hash Record"
            reason="Requires Stage 07 SQLite project transaction."
          />
          <Button onClick={() => props.onNavigate("viewport")}>
            Inspect Selected Rig in 3D Viewport
          </Button>
        </Card>
      </div>
    </div>
  );
}

/* 3. Faceset Studio */
export function FacesetStudioView(props: WorkspaceSharedProps) {
  const [gridPreset, setGridPreset] = useState<5 | 39 | 95 | 180>(39);
  const [bins, setBins] = useState<PoseBinRecord[]>(() => buildPilotPoseBins());
  const [selectedBinId, setSelectedBinId] = useState<string>("p0_y60");
  const [budgetCapUsd, setBudgetCapUsd] = useState("2.50");
  const [providerConsent, setProviderConsent] = useState(false);

  const selectedBin = bins.find((b) => b.id === selectedBinId) ?? bins[0];
  const occupiedCount = bins.filter((b) => b.origin !== "empty").length;
  const originalCount = bins.filter((b) => b.origin === "original").length;
  const syntheticCount = bins.filter((b) => b.origin === "synthetic").length;

  function updateBinStatus(status: "approved" | "rejected") {
    setBins((prev) =>
      prev.map((b) => (b.id === selectedBin.id ? { ...b, candidateStatus: status } : b))
    );
    props.onAnnounce(`Candidate ${selectedBin.id} marked ${status}.`);
  }

  return (
    <div className="stack-md">
      <div className="row-wrap" style={{ justifyContent: "space-between" }}>
        <div className="row-wrap" role="group" aria-label="Target pose grid presets">
          {([5, 39, 95, 180] as const).map((preset) => (
            <Button
              key={preset}
              size="sm"
              active={gridPreset === preset}
              aria-pressed={gridPreset === preset}
              onClick={() => setGridPreset(preset)}
            >
              {preset === 5
                ? "5-View Default"
                : preset === 39
                  ? "39-Bin Pilot"
                  : preset === 95
                    ? "95-Bin Pro"
                    : "180-Bin Full Head"}
            </Button>
          ))}
        </div>
        <div className="row-wrap">
          <Badge tone="success">Originals: {originalCount}</Badge>
          <Badge tone="synthetic">Synthetic: {syntheticCount}</Badge>
          <Badge tone="info">
            Occupied: {occupiedCount}/{gridPreset}
          </Badge>
        </div>
      </div>

      <div className="split-workstation">
        <Card
          title="Angle Coverage Matrix (Yaw −90°..+90° × Pitch −30°/0°/+30°)"
          description="Actual occupied pose bins calculated directly—never assumed as total minus five."
        >
          <div className="pose-grid" role="grid" aria-label="39-bin yaw and pitch coverage matrix">
            {bins.map((bin) => (
              <button
                key={bin.id}
                type="button"
                className="pose-bin"
                data-origin={bin.origin}
                data-selected={bin.id === selectedBin.id}
                aria-label={`Yaw ${bin.yawDeg}°, pitch ${bin.pitchDeg}°, ${bin.origin}, status ${bin.candidateStatus}`}
                onClick={() => setSelectedBinId(bin.id)}
              >
                {bin.yawDeg}
              </button>
            ))}
          </div>
          <p className="field-hint">
            Teal cells represent genuine camera observations; violet cells represent optional
            synthetic candidates. Back-of-head geometry remains explicitly estimated.
          </p>
        </Card>

        <div className="stack-md">
          <Card
            title={`Selected Pose Bin (${selectedBin.yawDeg}° yaw, ${selectedBin.pitchDeg}° pitch)`}
            description={`Provenance: ${selectedBin.origin} · Candidate: ${selectedBin.candidateStatus}`}
          >
            <div className="row-wrap">
              <Badge tone={selectedBin.origin === "original" ? "success" : "synthetic"}>
                {selectedBin.origin}
              </Badge>
              <Badge
                tone={
                  selectedBin.candidateStatus === "approved"
                    ? "success"
                    : selectedBin.candidateStatus === "rejected"
                      ? "danger"
                      : "warning"
                }
              >
                {selectedBin.candidateStatus}
              </Badge>
              <span className="field-hint mono">
                Confidence: {selectedBin.confidence ?? "—"}
              </span>
            </div>
            <div className="row-wrap">
              <Button
                size="sm"
                variant="secondary"
                disabled={selectedBin.origin !== "synthetic"}
                onClick={() => updateBinStatus("approved")}
              >
                Approve Candidate
              </Button>
              <Button
                size="sm"
                variant="danger"
                disabled={selectedBin.origin !== "synthetic"}
                onClick={() => updateBinStatus("rejected")}
              >
                Reject Candidate
              </Button>
            </div>
            {selectedBin.origin !== "synthetic" && (
              <p className="disabled-note">
                Candidate approval applies only to synthetic pose bins; originals remain immutable.
              </p>
            )}
          </Card>

          <Card
            title="Optional Provider & Budget Gate"
            description="Offline-first default: external image expansion requires explicit upload consent and cost ceiling."
          >
            <div className="field">
              <label htmlFor="budget-cap" className="field-label">
                Max Session Cost Ceiling (USD)
              </label>
              <input
                id="budget-cap"
                className="input mono"
                value={budgetCapUsd}
                onChange={(e) => setBudgetCapUsd(e.target.value)}
              />
            </div>
            <SwitchRow
              label="Explicit upload consent for selected authorized subject"
              hint="Required before Stage 15 provider broker can transmit reference guides."
              checked={providerConsent}
              onToggle={setProviderConsent}
            />
            <DisabledControl
              label="Expand Unoccupied Bins via Provider"
              reason="Offline mode locked until Stage 15 provider broker + API key provisioning."
            />
          </Card>
        </div>
      </div>
    </div>
  );
}

/* 4. 3D Viewport */
export function Viewport3DView(props: WorkspaceSharedProps) {
  const [yaw, setYaw] = useState(25);
  const [pitch, setPitch] = useState(10);
  const [zoom, setZoom] = useState(1);
  const [jawOpen, setJawOpen] = useState(0.2);
  const [blink, setBlink] = useState(0);
  const [pass, setPass] = useState<RenderPassId>("rgb");
  const [splitPercent, setSplitPercent] = useState(50);

  return (
    <div className="split-workstation">
      <div className="stack-md">
        <div className="row-wrap" style={{ justifyContent: "space-between" }}>
          <div className="row-wrap" role="tablist" aria-label="Render diagnostic passes">
            {(
              [
                ["rgb", "RGB"],
                ["depth", "Depth"],
                ["normals", "Normals"],
                ["motion", "Motion"],
                ["confidence", "Confidence"],
                ["ab", "Live A/B"],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={pass === id}
                className="tab-btn"
                onClick={() => setPass(id)}
              >
                {label}
              </button>
            ))}
          </div>
          <Button
            size="sm"
            onClick={() => {
              setYaw(0);
              setPitch(0);
              setZoom(1);
            }}
          >
            Reset Orbit (R)
          </Button>
        </div>

        <div className="viewport-canvas-wrap">
          <ViewportCanvas
            yawDeg={yaw}
            pitchDeg={pitch}
            zoom={zoom}
            jawOpen={jawOpen}
            blink={blink}
            pass={pass}
            splitPercent={splitPercent}
            theme={props.theme}
            onOrbitChange={(nextYaw, nextPitch) => {
              setYaw(nextYaw);
              setPitch(nextPitch);
            }}
          />
          <div className="viewport-hud">
            <span className="mono">
              Right-handed XYZ (m) · Yaw {yaw}° · Pitch {pitch}° · Zoom {zoom.toFixed(2)}×
            </span>
            <Badge tone="info">Adaptive 512px target · 24 FPS goal</Badge>
          </div>
        </div>
      </div>

      <Card
        title="Orbit & Expression Rig Controls"
        description="Keyboard-accessible camera controls and FLAME-aligned expression parameters."
      >
        <div className="field">
          <label htmlFor="orbit-yaw" className="field-label">
            Orbit Yaw ({yaw}°)
          </label>
          <input
            id="orbit-yaw"
            type="range"
            min={-180}
            max={180}
            value={yaw}
            className="range-input"
            onChange={(e) => setYaw(Number(e.target.value))}
          />
        </div>
        <div className="field">
          <label htmlFor="orbit-pitch" className="field-label">
            Orbit Pitch ({pitch}°)
          </label>
          <input
            id="orbit-pitch"
            type="range"
            min={-60}
            max={60}
            value={pitch}
            className="range-input"
            onChange={(e) => setPitch(Number(e.target.value))}
          />
        </div>
        <div className="field">
          <label htmlFor="orbit-zoom" className="field-label">
            Camera Zoom ({zoom.toFixed(2)}×)
          </label>
          <input
            id="orbit-zoom"
            type="range"
            min={0.6}
            max={1.6}
            step={0.05}
            value={zoom}
            className="range-input"
            onChange={(e) => setZoom(Number(e.target.value))}
          />
        </div>
        <div className="field">
          <label htmlFor="expr-jaw" className="field-label">
            Jaw Open ({jawOpen.toFixed(2)})
          </label>
          <input
            id="expr-jaw"
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={jawOpen}
            className="range-input"
            onChange={(e) => setJawOpen(Number(e.target.value))}
          />
        </div>
        <div className="field">
          <label htmlFor="expr-blink" className="field-label">
            Blink Closure ({blink.toFixed(2)})
          </label>
          <input
            id="expr-blink"
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={blink}
            className="range-input"
            onChange={(e) => setBlink(Number(e.target.value))}
          />
        </div>
        {pass === "ab" && (
          <div className="field">
            <label htmlFor="ab-wipe" className="field-label">
              A/B Wipe Split ({splitPercent}%)
            </label>
            <input
              id="ab-wipe"
              type="range"
              min={10}
              max={90}
              value={splitPercent}
              className="range-input"
              onChange={(e) => setSplitPercent(Number(e.target.value))}
            />
          </div>
        )}
      </Card>
    </div>
  );
}

/* 5. Timeline */
export function TimelineView(props: WorkspaceSharedProps) {
  const [frame, setFrame] = useState(120);
  const [playing, setPlaying] = useState(false);
  const [targetSubject, setTargetSubject] = useState("subject-1");
  const totalFrames = 480;

  return (
    <div className="stack-md">
      <Card
        title="Transport & Subject Selection"
        description="Timestamp-aligned driving performance and shot-cut boundaries."
        actions={
          <span className="badge badge-info mono">
            Frame {frame} / {totalFrames} (24.00 FPS)
          </span>
        }
      >
        <div className="row-wrap">
          <Button
            variant="primary"
            aria-pressed={playing}
            onClick={() => {
              setPlaying((p) => !p);
              props.onAnnounce(playing ? "Timeline paused." : "Timeline playing preview.");
            }}
          >
            {playing ? "Pause" : "Play Preview"}
          </Button>
          <Button onClick={() => setFrame((f) => Math.max(0, f - 1))}>Step Back −1f</Button>
          <Button onClick={() => setFrame((f) => Math.min(totalFrames, f + 1))}>
            Step Forward +1f
          </Button>
          <Button onClick={() => setFrame(0)}>Jump to Start</Button>
          <div className="field" style={{ minWidth: "14rem" }}>
            <label htmlFor="target-subject" className="sr-only">
              Active Target Subject
            </label>
            <select
              id="target-subject"
              className="select"
              value={targetSubject}
              onChange={(e) => setTargetSubject(e.target.value)}
            >
              <option value="subject-1">Subject 1 (Authorized Primary)</option>
              <option value="subject-2">Subject 2 (Protected Background)</option>
            </select>
          </div>
        </div>

        <div className="field">
          <label htmlFor="timeline-scrub" className="field-label">
            Playhead Position (Frame {frame})
          </label>
          <input
            id="timeline-scrub"
            type="range"
            min={0}
            max={totalFrames}
            value={frame}
            className="range-input"
            onChange={(e) => setFrame(Number(e.target.value))}
          />
        </div>

        <div className="timeline-tracks">
          {[
            { name: "Target Subject", start: 0, width: 78, protectedTrack: false },
            { name: "Pose & Expression", start: 4, width: 70, protectedTrack: false },
            { name: "Protected Region", start: 18, width: 62, protectedTrack: true },
            { name: "Shot Cut Markers", start: 45, width: 5, protectedTrack: false },
          ].map((track) => (
            <div key={track.name} className="timeline-track">
              <span className="field-label">{track.name}</span>
              <div className="timeline-bar">
                <div
                  className={`timeline-segment ${
                    track.protectedTrack ? "timeline-segment-protected" : ""
                  }`.trim()}
                  style={{ left: `${track.start}%`, width: `${track.width}%` }}
                />
                <div
                  className="timeline-playhead"
                  style={{ left: `${(frame / totalFrames) * 100}%` }}
                />
              </div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}

/* 6. Masks & Protection */
export function MasksView() {
  const [regionMode, setRegionMode] = useState<"face-only" | "full-head">("face-only");
  const [protectNonTarget, setProtectNonTarget] = useState(true);
  const [protectHands, setProtectHands] = useState(true);
  const [protectGlass, setProtectGlass] = useState(true);
  const [featherPx, setFeatherPx] = useState(6);

  return (
    <div className="grid-2col">
      <Card
        title="Protected-Region Policy"
        description="Non-target pixels outside the authorized composite boundary must remain bit-exact."
      >
        <div className="row-wrap" role="group" aria-label="Composite region mode">
          <Button
            size="sm"
            active={regionMode === "face-only"}
            aria-pressed={regionMode === "face-only"}
            onClick={() => setRegionMode("face-only")}
          >
            Face-Only Protected Region
          </Button>
          <Button
            size="sm"
            active={regionMode === "full-head"}
            aria-pressed={regionMode === "full-head"}
            onClick={() => setRegionMode("full-head")}
          >
            Full-Head Protected Region
          </Button>
        </div>

        <SwitchRow
          label="Protect non-target people"
          hint="Hard mask lock prevents overwriting unconsented faces in multi-person shots."
          checked={protectNonTarget}
          onToggle={setProtectNonTarget}
        />
        <SwitchRow
          label="Hand & foreground contact occlusion"
          hint="Preserves foreground hands and objects crossing the face plane."
          checked={protectHands}
          onToggle={setProtectHands}
        />
        <SwitchRow
          label="Transparent object & eyewear review"
          hint="Flags frames with glasses or transparent cups for manual boundary review."
          checked={protectGlass}
          onToggle={setProtectGlass}
        />
        <div className="field">
          <label htmlFor="mask-feather" className="field-label">
            Boundary Feather ({featherPx} px)
          </label>
          <input
            id="mask-feather"
            type="range"
            min={0}
            max={24}
            value={featherPx}
            className="range-input"
            onChange={(e) => setFeatherPx(Number(e.target.value))}
          />
        </div>
      </Card>

      <Card
        title="Uncertain-Frame Review Queue"
        description="Unsupported frames require review rather than silent hallucination."
      >
        <div className="alert alert-warning">
          <span>Frame 0214 · Glasses specular reflection · Confidence 0.61</span>
          <Badge tone="warning">Flagged</Badge>
        </div>
        <div className="alert">
          <span>Frame 0308 · Hand contact near lip boundary · Hand mask active</span>
          <Badge tone="success">Protected</Badge>
        </div>
        <DisabledControl
          label="Edit Raster Mask Brush"
          reason="Requires Stage 23 scene-protection mask canvas backend."
        />
      </Card>
    </div>
  );
}

/* 7. Model Manager */
export function ModelManagerView() {
  const [selectedModelId, setSelectedModelId] = useState(MODEL_REGISTRY_SUMMARY[0].id);
  const selected =
    MODEL_REGISTRY_SUMMARY.find((m) => m.id === selectedModelId) ?? MODEL_REGISTRY_SUMMARY[0];

  return (
    <div className="stack-md">
      <div className="alert">
        <span>
          Backed by <span className="mono">registry/models.json</span> and Stage 03 Ed25519 signed
          manifest policy. Quarantined and rejected assets cannot be enabled.
        </span>
        <Badge tone="success">2 Approved · 3 Quarantined · 1 Rejected</Badge>
      </div>

      <Card title="Model Registry & Procurement Status">
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Artifact</th>
                <th>License</th>
                <th>SHA-256 Prefix</th>
                <th>Size</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {MODEL_REGISTRY_SUMMARY.map((model) => (
                <tr key={model.id}>
                  <td>
                    <strong>{model.name}</strong>
                    <div className="field-hint">{model.reason}</div>
                  </td>
                  <td>{model.license}</td>
                  <td className="mono">{model.sha256Prefix}</td>
                  <td className="mono">{model.sizeLabel}</td>
                  <td>
                    <Badge
                      tone={
                        model.status === "approved"
                          ? "success"
                          : model.status === "quarantined"
                            ? "warning"
                            : "danger"
                      }
                    >
                      {model.status}
                    </Badge>
                  </td>
                  <td>
                    <Button
                      size="sm"
                      active={selectedModelId === model.id}
                      onClick={() => setSelectedModelId(model.id)}
                    >
                      Inspect
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card
        title={`Selected Artifact: ${selected.name}`}
        description={selected.reason}
      >
        <div className="row-wrap">
          <DisabledControl
            label={
              selected.status === "approved"
                ? "Install via Signed Manifest"
                : `Blocked (${selected.status})`
            }
            reason={
              selected.status === "approved"
                ? "Requires owner-provisioned release signature & local manifest path (Stage 03)."
                : selected.reason
            }
          />
        </div>
      </Card>
    </div>
  );
}

/* 8. Jobs & Queue */
export function JobsView({ onAnnounce }: { onAnnounce: (msg: string) => void }) {
  const [jobs, setJobs] = useState<JobEntry[]>(() => [...INITIAL_JOBS]);

  function cancelJob(id: string) {
    setJobs((prev) =>
      prev.map((j) =>
        j.id === id
          ? { ...j, status: "cancelled", note: "Cancelled safely; prior project output preserved." }
          : j
      )
    );
    onAnnounce(`Job ${id} cancelled safely.`);
  }

  function retryJob(id: string) {
    setJobs((prev) =>
      prev.map((j) =>
        j.id === id
          ? {
              ...j,
              status: "queued",
              device: "CPU Fallback",
              vramMb: 0,
              progress: 0,
              note: "Re-queued with explicit CPU fallback downgrade.",
            }
          : j
      )
    );
    onAnnounce(`Job ${id} re-queued on CPU fallback.`);
  }

  return (
    <div className="stack-md">
      <Card
        title="Scheduler Admission & VRAM Budget (Stage 05 Contract)"
        description="Bounded FIFO admission; simulated CUDA OOM unloads attempt and retries on CPU without corrupting project files."
      >
        <ProgressBar value={12} label="Active VRAM Allocation (1,280 / 10,240 MiB cap)" />
      </Card>

      <Card title="Worker Queue">
        <div className="stack-sm">
          {jobs.map((job) => (
            <div key={job.id} className="card card-elevated">
              <div className="card-header">
                <div>
                  <h3 className="card-title">{job.stage}</h3>
                  <p className="card-desc">{job.note}</p>
                </div>
                <div className="row-wrap">
                  <Badge tone={job.device === "CUDA:0" ? "info" : "neutral"}>{job.device}</Badge>
                  <Badge
                    tone={
                      job.status === "completed"
                        ? "success"
                        : job.status === "running"
                          ? "info"
                          : job.status === "cancelled"
                            ? "danger"
                            : "warning"
                    }
                  >
                    {job.status}
                  </Badge>
                </div>
              </div>
              <ProgressBar value={job.progress} label={`Progress (${job.id})`} />
              <div className="row-wrap">
                {(job.status === "running" || job.status === "queued") && (
                  <Button size="sm" variant="danger" onClick={() => cancelJob(job.id)}>
                    Cancel Safely
                  </Button>
                )}
                {job.status === "cancelled" && (
                  <Button size="sm" onClick={() => retryJob(job.id)}>
                    Retry on CPU Fallback
                  </Button>
                )}
              </div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}

/* 9. Diagnostics */
export function DiagnosticsView(props: WorkspaceSharedProps) {
  const [bundlePreview, setBundlePreview] = useState<string | null>(null);

  return (
    <div className="grid-2col">
      <Card
        title="Hardware Telemetry (Stage 05 Reference Probe)"
        description="Diagnostic capability snapshot; inference FPS remains unmeasured until benchmarked."
      >
        <div className="table-wrap">
          <table className="data-table">
            <tbody>
              <tr>
                <th>Host</th>
                <td>{STAGE05_HARDWARE_REF.host}</td>
              </tr>
              <tr>
                <th>CPU</th>
                <td>{STAGE05_HARDWARE_REF.cpu}</td>
              </tr>
              <tr>
                <th>RAM / Disk Free</th>
                <td className="mono">
                  {STAGE05_HARDWARE_REF.ramBytes} / {STAGE05_HARDWARE_REF.diskFreeBytes}
                </td>
              </tr>
              <tr>
                <th>GPU</th>
                <td>{STAGE05_HARDWARE_REF.gpu}</td>
              </tr>
              <tr>
                <th>CUDA Check</th>
                <td>{STAGE05_HARDWARE_REF.cudaCheck}</td>
              </tr>
              <tr>
                <th>FFmpeg Note</th>
                <td>{STAGE05_HARDWARE_REF.ffmpegNote}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </Card>

      <Card
        title="Supervisor IPC & Support Bundle"
        description="Redacted diagnostics exclude credentials, keys, and private media paths."
      >
        <div className="row-wrap">
          <Button
            variant="primary"
            disabled={props.protocolBusy}
            onClick={props.onCheckProtocol}
          >
            {props.protocolBusy ? "Verifying IPC…" : "Run IPC check_protocol"}
          </Button>
          <Button
            onClick={() => {
              const payload = JSON.stringify(
                {
                  stage: "06",
                  theme: props.theme,
                  density: props.density,
                  protocolStatus: props.protocolStatus,
                  redactedTokens: true,
                },
                null,
                2
              );
              setBundlePreview(payload);
              props.onAnnounce("Generated redacted support bundle preview.");
            }}
          >
            Preview Redacted Support Bundle
          </Button>
        </div>
        <p className="field-hint" role="status" aria-live="polite">
          {props.protocolStatus}
        </p>
        {bundlePreview && (
          <pre className="card card-elevated mono" style={{ margin: 0, overflowX: "auto" }}>
            {bundlePreview}
          </pre>
        )}
      </Card>
    </div>
  );
}

/* 10. Export */
export function ExportView() {
  const [codec, setCodec] = useState("h264-mp4");
  const [resolution, setResolution] = useState("1920x1080");
  const [verifyProtected, setVerifyProtected] = useState(true);
  const [linearLight, setLinearLight] = useState(true);
  const [outputPath, setOutputPath] = useState("exports/stage06_preview.mp4");

  const hasTraversal = outputPath.includes("..") || outputPath.startsWith("/") || outputPath.includes(":");

  return (
    <div className="grid-2col">
      <Card
        title="Video & Identity Export Configuration"
        description="Atomic file replacement with protected-pixel verification before lossy encoding."
      >
        <div className="field">
          <label htmlFor="export-codec" className="field-label">
            Container &amp; Codec
          </label>
          <select
            id="export-codec"
            className="select"
            value={codec}
            onChange={(e) => setCodec(e.target.value)}
          >
            <option value="h264-mp4">MP4 · H.264 (Software Baseline)</option>
            <option value="prores-mov">MOV · ProRes 422 HQ</option>
            <option value="faceset3d">Portable Identity (.faceset3d)</option>
          </select>
        </div>
        <div className="field">
          <label htmlFor="export-res" className="field-label">
            Target Resolution
          </label>
          <select
            id="export-res"
            className="select"
            value={resolution}
            onChange={(e) => setResolution(e.target.value)}
          >
            <option value="1280x720">1280 × 720 (HD Preview)</option>
            <option value="1920x1080">1920 × 1080 (Full HD)</option>
            <option value="3840x2160">3840 × 2160 (4K)</option>
          </select>
        </div>
        <div className="field">
          <label htmlFor="export-path" className="field-label">
            Relative Output Path (traversal-checked)
          </label>
          <input
            id="export-path"
            className="input mono"
            value={outputPath}
            onChange={(e) => setOutputPath(e.target.value)}
            aria-invalid={hasTraversal ? "true" : "false"}
          />
          {hasTraversal && (
            <span className="disabled-note" role="alert">
              Unsafe path rejected: use a relative path inside the project exports directory.
            </span>
          )}
        </div>
        <SwitchRow
          label="Verify protected pixels before encoding"
          hint="Enforces bit-exact invariance outside authorized composite mask."
          checked={verifyProtected}
          onToggle={setVerifyProtected}
        />
        <SwitchRow
          label="Linear-light compositing pipeline"
          hint="Prevents sRGB gamma halo artifacts along face boundaries."
          checked={linearLight}
          onToggle={setLinearLight}
        />
      </Card>

      <Card
        title="Preflight Gate"
        description="Export execution attaches in Stage 31 after render and composite gates."
      >
        <div className="alert">
          <span>
            Selected: <strong className="mono">{codec}</strong> @{" "}
            <strong className="mono">{resolution}</strong>
          </span>
          <Badge tone={hasTraversal ? "danger" : "success"}>
            {hasTraversal ? "Invalid Path" : "Path Safe"}
          </Badge>
        </div>
        <DisabledControl
          label="Start Atomic Export"
          reason="Requires Stage 31 export worker and ffprobe validation pipeline."
        />
      </Card>
    </div>
  );
}

/* 11. Settings */
export function SettingsView(props: WorkspaceSharedProps) {
  const [quality, setQuality] = useState<"draft" | "standard" | "ultra" | "cinematic">("standard");
  const [cacheNotice, setCacheNotice] = useState("Cache clean · 0 active artifacts");

  return (
    <div className="grid-2col">
      <Card
        title="Appearance & Accessibility"
        description="Dual accessible themes, studio density, and reduced-motion preferences."
      >
        <SwitchRow
          label="Light Theme"
          hint="Switch between default Dark Studio and high-contrast Light Studio."
          checked={props.theme === "light"}
          onToggle={(light) => props.onSetTheme(light ? "light" : "dark")}
        />
        <SwitchRow
          label="Compact Workstation Density"
          hint="Tightens control height and table padding for dense 1280×720 viewports."
          checked={props.density === "compact"}
          onToggle={(compact) => props.onSetDensity(compact ? "compact" : "studio")}
        />
        <SwitchRow
          label="Reduce Motion"
          hint="Disables UI transition timing independently of OS reduced-motion."
          checked={props.reducedMotion}
          onToggle={props.onSetReducedMotion}
        />
      </Card>

      <Card
        title="Offline Policy, Quality Profile & Cache"
        description="Network calls remain disabled by default; cache keys track provenance and consent."
      >
        <SwitchRow
          label="Offline-Only Core Mode"
          hint="Core operation requires zero outbound network after approved assets install."
          checked={true}
          disabled={true}
          disabledReason="Network broker stays disabled until Stage 15 opt-in consent."
          onToggle={() => {}}
        />
        <div className="field">
          <label htmlFor="quality-profile" className="field-label">
            Default Render Quality Profile
          </label>
          <select
            id="quality-profile"
            className="select"
            value={quality}
            onChange={(e) => setQuality(e.target.value as typeof quality)}
          >
            <option value="draft">Draft — Deterministic Mesh Preview</option>
            <option value="standard">Standard — Gaussian Appearance</option>
            <option value="ultra">Ultra — High-Res Gaussian + Refined Masks</option>
            <option value="cinematic">Cinematic — Expensive Post-Validation Refinement</option>
          </select>
        </div>
        <div className="row-wrap">
          <Button
            size="sm"
            onClick={() => {
              setCacheNotice("Content-addressed cache state verified (0 orphaned bytes).");
              props.onAnnounce("Cache state verified.");
            }}
          >
            Verify Content-Addressed Cache
          </Button>
          <span className="field-hint">{cacheNotice}</span>
        </div>
      </Card>
    </div>
  );
}

/* 12. Component Catalog */
export function CatalogView(props: WorkspaceSharedProps) {
  const [sampleTab, setSampleTab] = useState<"tokens" | "controls" | "states">("tokens");
  const [sampleSwitch, setSampleSwitch] = useState(true);

  return (
    <div className="stack-md">
      <div className="row-wrap" role="tablist" aria-label="Component catalog sections">
        {(
          [
            ["tokens", "Design Tokens & Contrast"],
            ["controls", "Interactive Primitives"],
            ["states", "Empty / Loading / Error States"],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={sampleTab === id}
            className="tab-btn"
            onClick={() => setSampleTab(id)}
          >
            {label}
          </button>
        ))}
      </div>

      {sampleTab === "tokens" && (
        <Card
          title="Semantic Color & Contrast Token Pairs"
          description="Every token pair maintains >= 4.5:1 text contrast and >= 3:1 control outline contrast in both themes."
        >
          <div className="grid-cards">
            {TOKEN_SWATCHES.map((swatch) => (
              <div key={swatch.name} className="stack-sm">
                <div
                  className="swatch-box"
                  style={{
                    background: `var(${swatch.name})`,
                    color: `var(${swatch.pair})`,
                  }}
                >
                  <span>{swatch.label}</span>
                  <span className="mono">
                    {props.theme === "dark" ? swatch.darkHex : swatch.lightHex}
                  </span>
                </div>
                <span className="field-hint mono">
                  {swatch.name} / {swatch.pair}
                </span>
              </div>
            ))}
          </div>
        </Card>
      )}

      {sampleTab === "controls" && (
        <div className="grid-2col">
          <Card title="Buttons & Provenance Badges">
            <div className="row-wrap">
              <Button variant="primary" onClick={() => props.onAnnounce("Primary action clicked.")}>
                Primary Action
              </Button>
              <Button variant="secondary" onClick={() => props.onAnnounce("Secondary action clicked.")}>
                Protected Action
              </Button>
              <Button onClick={() => props.onAnnounce("Default action clicked.")}>Default</Button>
              <Button variant="ghost" onClick={props.onOpenPalette}>
                Command Palette
              </Button>
              <Button variant="danger" onClick={() => props.onAnnounce("Destructive action test.")}>
                Destructive
              </Button>
            </div>
            <div className="row-wrap">
              <Badge tone="success">Original / Approved</Badge>
              <Badge tone="synthetic">Synthetic / Inferred</Badge>
              <Badge tone="warning">Quarantined / Review</Badge>
              <Badge tone="danger">Rejected / Error</Badge>
              <Badge tone="info">System Telemetry</Badge>
            </div>
            <DisabledControl
              label="Disabled Backend Action"
              reason="No placeholder controls: every disabled action explains its gating stage."
            />
          </Card>

          <Card title="Inputs, Switches & Progress">
            <div className="field">
              <label htmlFor="catalog-input" className="field-label">
                Labeled Text Field
              </label>
              <input
                id="catalog-input"
                className="input"
                defaultValue="Authorized calibration input"
              />
            </div>
            <SwitchRow
              label="Accessible ARIA Switch"
              hint="Keyboard Space/Enter toggles state cleanly."
              checked={sampleSwitch}
              onToggle={setSampleSwitch}
            />
            <ProgressBar value={72} label="Pipeline Progress Bar" />
          </Card>
        </div>
      )}

      {sampleTab === "states" && (
        <div className="stack-md">
          <EmptyState
            title="Empty State Pattern"
            body="Fresh launch and zero-match filters clearly tell the user why the canvas is empty and offer a safe next step."
            action={
              <Button variant="primary" onClick={() => props.onNavigate("dashboard")}>
                Go to Project Dashboard
              </Button>
            }
          />
          <LoadingState
            title="Loading State Pattern"
            detail="Exposes aria-busy and provides an explicit cancellation path."
            onCancel={() => props.onAnnounce("Cancelled loading preview.")}
          />
          <ErrorState
            title="Error & Recovery Pattern"
            detail="Explains what failed without corrupting project files and offers immediate recovery."
            onRetry={() => props.onAnnounce("Retried operation.")}
            onDismiss={() => props.onAnnounce("Dismissed error alert.")}
          />
        </div>
      )}
    </div>
  );
}
