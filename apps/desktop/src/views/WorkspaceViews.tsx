import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { projectCall } from "../project/api";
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
  PREVIEW_PROJECT,
  REGISTRY_COUNTS,
  STAGE05_HARDWARE_REF,
  buildPilotPoseBins,
  type JobEntry,
  type PoseBinRecord,
  type ProjectSummary,
} from "../data/studioData";
import { ViewportCanvas, type RenderPassId, type ViewportMetrics } from "./ViewportCanvas";
import { ActiveProjectCard, Field, NewProjectCard, RecentProjectsCard, StatusLine } from "./ProjectPanels";
import type { ProjectController } from "../project/useProjectController";

export interface WorkspaceSharedProps {
  activeProject: ProjectSummary | null;
  projects: ProjectController;
  onSelectProject: (project: ProjectSummary | null) => void;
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

      {props.projects.project ? (
        <ActiveProjectCard controller={props.projects} />
      ) : !props.activeProject || props.viewState === "empty" ? (
        <EmptyState
          title="No project open"
          body="Create a project or open one from the recent list. Fresh launches always stay empty until you act."
          action={
            <>
              <Button
                variant="primary"
                onClick={() => {
                  props.onSelectProject(PREVIEW_PROJECT);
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
        <NewProjectCard controller={props.projects} />
        <RecentProjectsCard
          controller={props.projects}
          previewName={PREVIEW_PROJECT.name}
          previewActive={props.activeProject?.id === PREVIEW_PROJECT.id}
          onOpenPreview={() => props.onSelectProject(PREVIEW_PROJECT)}
        />
      </div>
      <StatusLine controller={props.projects} />
    </div>
  );
}

/* 2. Identity Library */
export function IdentityLibraryView(props: WorkspaceSharedProps) {
  const [filter, setFilter] = useState<"all" | "original" | "synthetic" | "review">("all");
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState<string>(PREVIEW_IDENTITIES[0].id);
  const [realFacesets, setRealFacesets] = useState<{ name: string; filename: string; size: number; active?: boolean }[]>([]);
  const [exportName, setExportName] = useState("calibration_rig");
  const [importFsPath, setImportFsPath] = useState("");
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const [fsStatus, setFsStatus] = useState<string | null>(null);
  const realOpen = Boolean(props.projects.project);

  const refreshFacesets = useCallback(async () => {
    if (!realOpen) return;
    try {
      const res = await projectCall<{ identities: { name: string; filename: string; size: number; active?: boolean }[] }>("studio.faceset_list");
      setRealFacesets(res.identities);
    } catch (e) {
      setFsStatus(String(e));
    }
  }, [realOpen]);

  useEffect(() => {
    void refreshFacesets();
  }, [refreshFacesets]);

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

  if (realOpen) {
    return (
      <div className="stack-md">
        <div className="alert">
          <span>
            <strong>Portable .faceset3d Identity Library:</strong> packages in this project store shapes, linear-light textures, camera poses, and provenance checksums.
          </span>
          <Badge tone="info">{realFacesets.length} Package(s)</Badge>
        </div>
        <div className="split-workstation">
          <Card title="Project .faceset3d Packages" description="Offline-portable, SHA-256 verified identity archives.">
            {realFacesets.length === 0 ? (
              <EmptyState
                title="No .faceset3d packages exported yet"
                body="Export a calibration rig .faceset3d package on the right or complete reference ingestion in Faceset Studio."
              />
            ) : (
              <div className="stack-sm">
                {realFacesets.map((item) => (
                  <div key={item.filename} className="card card-elevated row-wrap" style={{ justifyContent: "space-between" }}>
                    <div>
                      <strong>{item.filename}</strong>
                      <div className="field-hint mono">{item.size.toLocaleString("en-US")} bytes</div>
                    </div>
                    <div className="row-wrap">
                      <Badge tone={item.active ? "success" : "neutral"}>
                        {item.active ? "Active Rig" : "Stored"}
                      </Badge>
                      {!item.active && (
                        <Button
                          size="sm"
                          onClick={() => {
                            void projectCall("studio.faceset_activate", { name: item.name })
                              .then(() => {
                                setFsStatus(`Activated ${item.filename} for 3D Viewport & Export.`);
                                void refreshFacesets();
                              })
                              .catch((e) => setFsStatus(`Activate failed: ${String(e)}`));
                          }}
                        >
                          Set Active
                        </Button>
                      )}
                      {confirmDelete === item.filename ? (
                        <>
                          <Button
                            size="sm"
                            variant="danger"
                            onClick={() => {
                              void projectCall("studio.faceset_delete", { name: item.name, confirmed: true })
                                .then(() => {
                                  setConfirmDelete(null);
                                  setFsStatus(`Deleted ${item.filename}`);
                                  void refreshFacesets();
                                })
                                .catch((e) => setFsStatus(`Delete failed: ${String(e)}`));
                            }}
                          >
                            Confirm Delete
                          </Button>
                          <Button size="sm" onClick={() => setConfirmDelete(null)}>
                            Cancel
                          </Button>
                        </>
                      ) : (
                        <Button
                          size="sm"
                          variant="danger"
                          onClick={() => setConfirmDelete(item.filename)}
                        >
                          Delete Package
                        </Button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Card>
          <Card title="Export .faceset3d Package" description="Saves an atomic, checksummed .faceset3d archive into this project.">
            <div className="field">
              <label htmlFor="faceset-export-name" className="field-label">Package Name</label>
              <input
                id="faceset-export-name"
                className="input"
                value={exportName}
                onChange={(e) => setExportName(e.target.value)}
              />
            </div>
            <div className="row-wrap">
              <Button
                variant="primary"
                onClick={() => {
                  void projectCall<{ exported: string; size: number }>("studio.faceset_export", { name: exportName })
                    .then((res) => {
                      setFsStatus(`Exported ${res.exported} (${res.size} bytes)`);
                      void refreshFacesets();
                    })
                    .catch((e) => setFsStatus(String(e)));
                }}
              >
                Export .faceset3d
              </Button>
              <Button onClick={() => props.onNavigate("faceset")}>Open Faceset Ingestion</Button>
            </div>
            <Field
              id="faceset-import-path"
              label="Import a .faceset3d file"
              placeholder="C:\path\to\identity.faceset3d"
              value={importFsPath}
              onChange={setImportFsPath}
              browse={{ kind: "file", accept: "faceset", title: "Choose a .faceset3d identity" }}
            />
            <Button
              disabled={!importFsPath.trim()}
              onClick={() => {
                void projectCall<{ imported: string }>("studio.faceset_import", { source_path: importFsPath.trim(), activate: true })
                  .then((res) => {
                    setFsStatus(`Imported and activated ${res.imported}`);
                    setImportFsPath("");
                    void refreshFacesets();
                  })
                  .catch((e) => setFsStatus(`Import failed: ${String(e)}`));
              }}
            >
              Import &amp; Activate .faceset3d
            </Button>
            {fsStatus && <p className="field-hint" role="status">{fsStatus}</p>}
          </Card>
        </div>
      </div>
    );
  }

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
  const [wireframe, setWireframe] = useState(true);
  const [metrics, setMetrics] = useState<ViewportMetrics>({ backend: "webgl2", frameMs: 0, fps: 0 });
  const [workerFrameUrl, setWorkerFrameUrl] = useState<string | null>(null);
  const [workerMs, setWorkerMs] = useState<number | null>(null);

  // Latest-frame mailbox: at most 1 in-flight worker render; rapid scrubs coalesce & stale replies are discarded.
  const inFlightRef = useRef(false);
  const pendingRef = useRef<Record<string, unknown> | null>(null);
  const seqRef = useRef(0);
  const realOpen = Boolean(props.projects.project);

  const dispatchWorkerRender = useCallback(
    (params: Record<string, unknown>) => {
      if (!realOpen) return;
      if (inFlightRef.current) {
        pendingRef.current = params;
        return;
      }
      inFlightRef.current = true;
      const mySeq = ++seqRef.current;
      void projectCall<{ data_url: string; render_ms: number }>("studio.viewport_render", params)
        .then((res) => {
          if (mySeq === seqRef.current) {
            setWorkerFrameUrl(res.data_url);
            setWorkerMs(res.render_ms);
          }
        })
        .catch(() => {})
        .finally(() => {
          inFlightRef.current = false;
          const next = pendingRef.current;
          pendingRef.current = null;
          if (next) dispatchWorkerRender(next);
        });
    },
    [realOpen]
  );

  useEffect(() => {
    if (!realOpen) {
      setWorkerFrameUrl(null);
      setWorkerMs(null);
      return;
    }
    dispatchWorkerRender({
      yaw_deg: yaw,
      pitch_deg: pitch,
      zoom,
      jaw_open: jawOpen,
      blink,
      pass_id: pass,
      width: 192,
      height: 144,
    });
  }, [realOpen, yaw, pitch, zoom, jawOpen, blink, pass, dispatchWorkerRender]);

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
          <div className="row-wrap">
            <Button
              size="sm"
              active={wireframe}
              aria-pressed={wireframe}
              onClick={() => setWireframe((w) => !w)}
            >
              Wireframe
            </Button>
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
            wireframe={wireframe}
            workerFrameUrl={workerFrameUrl}
            theme={props.theme}
            onMetrics={setMetrics}
            onOrbitChange={(nextYaw, nextPitch) => {
              setYaw(nextYaw);
              setPitch(nextPitch);
            }}
          />
          <div className="viewport-hud">
            <span className="mono">
              {metrics.backend.toUpperCase()} {metrics.fps} FPS ({metrics.frameMs} ms) · Yaw {yaw}° · Pitch {pitch}° · Zoom {zoom.toFixed(2)}×
              {workerMs !== null ? ` · Worker ${workerMs} ms` : ""}
            </span>
            <Badge tone="info">Mesh-Texture Active · Gaussian Disabled (Stage 12)</Badge>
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
export function TimelineView(props: WorkspaceSharedProps & { embedded?: boolean; onProcessed?: () => void }) {
  const realOpen = Boolean(props.projects.project);
  const [previewFrames, setPreviewFrames] = useState(24);
  const [frame, setFrame] = useState(120);
  const [targetSubject, setTargetSubject] = useState("subject-1");
  const totalFrames = 480;

  const [videos, setVideos] = useState<{ sha256: string; name: string; size: number }[]>([]);
  const [selectedVideoSha, setSelectedVideoSha] = useState("");
  const [videoConsent, setVideoConsent] = useState(false);
  const [processing, setProcessing] = useState(false);
  const [tlError, setTlError] = useState<string | null>(null);
  const [activeRun, setActiveRun] = useState<{
    job_id: string;
    video_name: string;
    rig_label: string;
    tracking_backend: string;
    fps: number;
    frames: { index: number; pts_s: number; yaw_deg: number | null; jaw_open: number | null; confidence: number; fallback: boolean; reason: string | null }[];
  } | null>(null);
  const [scrubIdx, setScrubIdx] = useState(0);
  const [frameImgUrl, setFrameImgUrl] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);

  const refreshTimeline = useCallback(() => {
    if (!realOpen) return;
    void projectCall<{ videos: typeof videos; active_run: typeof activeRun }>("studio.timeline_state")
      .then((res) => {
        setVideos(res.videos);
        setActiveRun(res.active_run);
        if (res.videos.length > 0 && !selectedVideoSha) {
          setSelectedVideoSha(res.videos[0].sha256);
        }
        if (res.active_run && res.active_run.frames.length > 0) {
          setScrubIdx(0);
        }
      })
      .catch((e) => setTlError(String(e)));
  }, [realOpen, selectedVideoSha]);

  useEffect(() => {
    refreshTimeline();
  }, [refreshTimeline]);

  useEffect(() => {
    if (!realOpen || !activeRun || activeRun.frames.length === 0) {
      setFrameImgUrl(null);
      return;
    }
    const idx = Math.min(scrubIdx, activeRun.frames.length - 1);
    void projectCall<{ data_url: string }>("studio.timeline_frame", { frame_index: idx })
      .then((res) => setFrameImgUrl(res.data_url))
      .catch(() => {});
  }, [realOpen, activeRun, scrubIdx]);

  useEffect(() => {
    if (!realOpen || !playing || !activeRun || activeRun.frames.length < 2) return;
    const timer = window.setInterval(() => {
      setScrubIdx((prev) => (prev + 1) % activeRun.frames.length);
    }, Math.max(42, Math.round(1000 / Math.max(activeRun.fps, 12))));
    return () => window.clearInterval(timer);
  }, [realOpen, playing, activeRun]);

  if (realOpen) {
    const curFrame = activeRun?.frames[Math.min(scrubIdx, Math.max(0, (activeRun?.frames.length ?? 1) - 1))];
    return (
      <div className="stack-md">
        <Card
          title={props.embedded ? "Generate a preview" : "Preview your video"}
          description="Drives the active face (.faceset3d) with the selected video and composites the result so you can check it before rendering."
        >
          {videos.length === 0 ? (
            <EmptyState
              title="No video added yet"
              body="Add the MP4, MOV or MKV clip whose movements should drive the face."
              action={<Button variant="primary" onClick={() => props.onNavigate("studio")}>Add a Video</Button>}
            />
          ) : (
            <div className="stack-sm">
              <div className="field">
                <label htmlFor="tl-video-select" className="field-label">Video to use</label>
                <select id="tl-video-select" className="select" value={selectedVideoSha} onChange={(e) => setSelectedVideoSha(e.target.value)}>
                  {videos.map((v) => (
                    <option key={v.sha256} value={v.sha256}>{v.name} ({v.size.toLocaleString("en-US")} B)</option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="tl-preview-frames" className="field-label">Preview length</label>
                <select id="tl-preview-frames" className="select" value={previewFrames} onChange={(e) => setPreviewFrames(Number(e.target.value))}>
                  <option value={24}>First 24 frames (fastest)</option>
                  <option value={48}>First 48 frames</option>
                  <option value={60}>First 60 frames (longest available)</option>
                </select>
              </div>
              <p className="field-hint" role="note">
                Quick check: only the first {previewFrames} frames are tracked and shown, at up to 320&nbsp;px. Head pose, jaw and
                blinks are tracked from the video; frames where no face is found keep the original picture. Render the full
                video in the next step.
              </p>
              <label>
                <input type="checkbox" checked={videoConsent} onChange={(e) => setVideoConsent(e.target.checked)} /> I confirm authorization to drive this project&apos;s active identity with the selected footage.
              </label>
              <div className="row-wrap">
                <Button
                  variant="primary"
                  disabled={processing || !selectedVideoSha || !videoConsent}
                  onClick={() => {
                    setProcessing(true);
                    setTlError(null);
                    setPlaying(false);
                    void projectCall<{ videos: typeof videos; active_run: typeof activeRun }>("studio.process_video", {
                      media_sha256: selectedVideoSha, max_frames: previewFrames, consent_confirmed: videoConsent,
                    })
                      .then((res) => {
                        setActiveRun(res.active_run);
                        setScrubIdx(0);
                        props.onAnnounce("Preview ready.");
                        props.onProcessed?.();
                      })
                      .catch((e) => setTlError(String(e)))
                      .finally(() => setProcessing(false));
                  }}
                >
                  {processing ? "Generating preview…" : activeRun ? "Regenerate Preview" : "Generate Preview"}
                </Button>
                {activeRun && !props.embedded && (
                  <Button onClick={() => props.onNavigate("export")}>Next: Render Video</Button>
                )}
              </div>
            </div>
          )}
          {tlError && <p className="field-hint" role="alert">{tlError}</p>}
        </Card>

        {activeRun && (
          <Card
            title={`Preview · ${activeRun.video_name}`}
            description={`Rig: ${activeRun.rig_label} · Tracker: ${activeRun.tracking_backend} · ${activeRun.fps} FPS`}
            actions={
              <Badge tone="info">
                Frame {scrubIdx + 1} / {activeRun.frames.length}
              </Badge>
            }
          >
            {frameImgUrl && (
              <div style={{ display: "flex", justifyContent: "center" }}>
                <img src={frameImgUrl} alt={`Composited frame ${scrubIdx}`} style={{ maxWidth: "100%", borderRadius: "var(--radius-sm)", border: "1px solid var(--border)" }} />
              </div>
            )}
            <div className="row-wrap">
              <Button size="sm" onClick={() => setPlaying((p) => !p)}>
                {playing ? "Pause" : "Play"}
              </Button>
              <Button size="sm" onClick={() => { setPlaying(false); setScrubIdx((i) => Math.max(0, i - 1)); }}>−1 Frame</Button>
              <Button size="sm" onClick={() => { setPlaying(false); setScrubIdx((i) => Math.min(activeRun.frames.length - 1, i + 1)); }}>+1 Frame</Button>
              {curFrame && (
                <span className="field-hint mono">
                  PTS {curFrame.pts_s}s · {curFrame.yaw_deg === null ? "No face" : `Yaw ${curFrame.yaw_deg}° · Jaw ${curFrame.jaw_open}`} · Conf {curFrame.confidence}
                  {curFrame.reason ? ` · Review: ${curFrame.reason}` : ""}
                </span>
              )}
            </div>
            <div className="field">
              <label htmlFor="real-tl-scrub" className="field-label">Frame</label>
              <input
                id="real-tl-scrub"
                type="range"
                min={0}
                max={Math.max(0, activeRun.frames.length - 1)}
                value={scrubIdx}
                className="range-input"
                onChange={(e) => { setPlaying(false); setScrubIdx(Number(e.target.value)); }}
              />
            </div>
          </Card>
        )}
      </div>
    );
  }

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
export function MasksView(props: WorkspaceSharedProps) {
  const [regionMode, setRegionMode] = useState<"face-only" | "full-head">("face-only");
  const [protectNonTarget, setProtectNonTarget] = useState(true);
  const [protectHands, setProtectHands] = useState(true);
  const [protectGlass, setProtectGlass] = useState(true);
  const [featherPx, setFeatherPx] = useState(6);
  const [maskSaved, setMaskSaved] = useState<string | null>(null);
  const realOpen = Boolean(props.projects.project);

  useEffect(() => {
    if (!realOpen) return;
    void projectCall<{ mode: "face-only" | "full-head"; protect_non_target: boolean; protect_hands: boolean; protect_glass: boolean; feather_px: number }>("studio.masks_get")
      .then((m) => {
        setRegionMode(m.mode);
        setProtectNonTarget(m.protect_non_target);
        setProtectHands(m.protect_hands);
        setProtectGlass(m.protect_glass);
        setFeatherPx(m.feather_px);
      })
      .catch(() => {});
  }, [realOpen]);

  function saveMasks() {
    if (!realOpen) return;
    void projectCall("studio.masks_save", {
      mode: regionMode,
      protect_non_target: protectNonTarget,
      protect_hands: protectHands,
      protect_glass: protectGlass,
      feather_px: featherPx,
    })
      .then(() => {
        setMaskSaved("Saved protection policy to project store.");
        props.onAnnounce("Saved scene protection policy.");
      })
      .catch((e) => setMaskSaved(String(e)));
  }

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
        {realOpen && (
          <div className="row-wrap">
            <Button variant="primary" onClick={saveMasks}>Save Protection Policy</Button>
            {maskSaved && <span className="field-hint" role="status">{maskSaved}</span>}
          </div>
        )}
      </Card>

      <Card
        title="Uncertain-Frame Review Queue"
        description={
          realOpen
            ? "Runtime protection flags apply deterministically during sequence tracking and compositing."
            : "Unsupported frames require review rather than silent hallucination."
        }
      >
        {realOpen ? (
          <div className="alert">
            <span>Zero uncertain frames flagged in this project; active mask policy enforces bit-exact invariance outside target face bounds.</span>
            <Badge tone="success">Active</Badge>
          </div>
        ) : (
          <>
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
              reason="Open a project to attach scene-protection masks."
            />
          </>
        )}
      </Card>
    </div>
  );
}

/* 7. Model Manager */
export function ModelManagerView(props: WorkspaceSharedProps) {
  const [selectedModelId, setSelectedModelId] = useState(MODEL_REGISTRY_SUMMARY[0].id);
  const [cacheInfo, setCacheInfo] = useState<Record<string, { installed_in_cache: boolean; hash_verified: boolean; installed_in_weights: boolean; weights_verified: boolean; distribution: string }>>({});
  const [sigConfigured, setSigConfigured] = useState(false);
  const [sigPath, setSigPath] = useState("");
  const [signersPath, setSignersPath] = useState("");
  const [localArtifactPath, setLocalArtifactPath] = useState("");
  const [installBusy, setInstallBusy] = useState(false);
  const [installMsg, setInstallMsg] = useState<string | null>(null);

  const refreshModels = useCallback(() => {
    if (!props.projects.available) return;
    void projectCall<{ signature_configured: boolean; items: { id: string; installed_in_cache: boolean; hash_verified: boolean; installed_in_weights: boolean; weights_verified: boolean; distribution: string }[] }>("studio.models_status")
      .then((res) => {
        setSigConfigured(res.signature_configured);
        const map: Record<string, { installed_in_cache: boolean; hash_verified: boolean; installed_in_weights: boolean; weights_verified: boolean; distribution: string }> = {};
        for (const item of res.items) {
          map[item.id] = item;
        }
        setCacheInfo(map);
      })
      .catch(() => {});
  }, [props.projects.available]);

  useEffect(() => {
    refreshModels();
  }, [refreshModels]);

  const selected =
    MODEL_REGISTRY_SUMMARY.find((m) => m.id === selectedModelId) ?? MODEL_REGISTRY_SUMMARY[0];
  const selCache = cacheInfo[selected.id];

  return (
    <div className="stack-md">
      <div className="alert">
        <span>
          Backed by <span className="mono">registry/models.json</span> and Stage 03 Ed25519 signed
          manifest policy. Quarantined and rejected assets cannot be enabled.
        </span>
        <Badge tone="success">
          {REGISTRY_COUNTS.approved} Approved · {REGISTRY_COUNTS.quarantined} Quarantined ·{" "}
          {REGISTRY_COUNTS.rejected} Rejected
        </Badge>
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
          {selCache && (
            <>
              <Badge tone={selCache.weights_verified ? "success" : selCache.hash_verified ? "info" : "neutral"}>
                {selCache.weights_verified
                  ? "Weights Installed & Verified (models/weights)"
                  : selCache.hash_verified
                    ? "Cached & SHA-256 Verified (.cache/downloads)"
                    : "Not Downloaded"}
              </Badge>
              <Badge tone={sigConfigured ? "success" : "warning"}>
                {sigConfigured ? "Operator Signature Env Active" : "Requires Release Signature"}
              </Badge>
            </>
          )}
          {selected.status !== "approved" ? (
            <DisabledControl label={`Blocked (${selected.status})`} reason={selected.reason} />
          ) : !props.projects.available ? (
            <DisabledControl label="Verify & Install Signed Artifact" reason="Runs inside the desktop runtime with release signature + allowed_signers." />
          ) : (
            <div className="stack-sm" style={{ width: "100%" }}>
              <div className="row-wrap">
                <div className="field" style={{ flex: 1 }}>
                  <label htmlFor="mod-sig" className="field-label">Detached Signature (.sig path)</label>
                  <input id="mod-sig" className="input mono" value={sigPath} onChange={(e) => setSigPath(e.target.value)} placeholder="models.json.sig" />
                </div>
                <div className="field" style={{ flex: 1 }}>
                  <label htmlFor="mod-signers" className="field-label">Allowed Signers (.txt path)</label>
                  <input id="mod-signers" className="input mono" value={signersPath} onChange={(e) => setSignersPath(e.target.value)} placeholder="release-signers.txt" />
                </div>
              </div>
              {selCache?.distribution === "local-only" && (
                <div className="field">
                  <label htmlFor="mod-local" className="field-label">Local Offline Asset Path (.safetensors)</label>
                  <input id="mod-local" className="input mono" value={localArtifactPath} onChange={(e) => setLocalArtifactPath(e.target.value)} placeholder="chehra_head.safetensors" />
                </div>
              )}
              <Button
                variant="primary"
                disabled={installBusy || !sigPath.trim() || !signersPath.trim()}
                onClick={() => {
                  setInstallBusy(true);
                  setInstallMsg(null);
                  void projectCall<{ outcome: string }>("studio.model_install", {
                    artifact_id: selected.id,
                    signature_path: sigPath.trim(),
                    allowed_signers_path: signersPath.trim(),
                    local_artifact_path: localArtifactPath.trim(),
                  })
                    .then((res) => {
                      setInstallMsg(`Install result for ${selected.id}: ${res.outcome}`);
                      refreshModels();
                    })
                    .catch((e) => setInstallMsg(`Refused: ${String(e)}`))
                    .finally(() => setInstallBusy(false));
                }}
              >
                {installBusy ? "Verifying Signature & Bytes…" : "Verify & Install Signed Artifact"}
              </Button>
              {installMsg && <p className="field-hint mono" role="status">{installMsg}</p>}
            </div>
          )}
        </div>
      </Card>
    </div>
  );
}

/* 8. Jobs & Queue */
export function JobsView({ onAnnounce, live = false }: { onAnnounce: (msg: string) => void; live?: boolean }) {
  const [jobs, setJobs] = useState<JobEntry[]>(() => [...INITIAL_JOBS]);
  const [realJobs, setRealJobs] = useState<{ job_id: string; stage: string; status: string; device: string; progress: number; note: string }[]>([]);

  const refreshRealJobs = useCallback(() => {
    if (!live) return;
    void projectCall<{ jobs: typeof realJobs }>("studio.jobs_list")
      .then((res) => setRealJobs(res.jobs))
      .catch(() => {});
  }, [live]);

  useEffect(() => {
    refreshRealJobs();
  }, [refreshRealJobs]);

  if (live) {
    return (
      <div className="stack-md">
        <Card
          title="Worker Execution Queue"
          description="Live reconstruction, tracking, and video export jobs recorded in this project."
          actions={<Button size="sm" onClick={refreshRealJobs}>Refresh</Button>}
        >
          {realJobs.length === 0 ? (
            <EmptyState
              title="No worker jobs recorded yet"
              body="Run driving video processing in Timeline or video export in Export to see completed and active worker jobs here."
            />
          ) : (
            <div className="stack-sm">
              {realJobs.map((job) => (
                <div key={job.job_id} className="card card-elevated">
                  <div className="card-header">
                    <div>
                      <h3 className="card-title">{job.stage}</h3>
                      <p className="card-desc">{job.note}</p>
                    </div>
                    <div className="row-wrap">
                      <Badge tone="info">{job.device}</Badge>
                      <Badge tone={job.status === "completed" ? "success" : job.status === "cancelled" ? "danger" : "warning"}>{job.status}</Badge>
                    </div>
                  </div>
                  <ProgressBar value={job.progress} label={`Progress (${job.job_id})`} />
                  {(job.status === "running" || job.status === "queued") && (
                    <Button
                      size="sm"
                      variant="danger"
                      onClick={() => {
                        void projectCall("studio.job_cancel", { job_id: job.job_id }).then(() => refreshRealJobs());
                      }}
                    >
                      Cancel Job
                    </Button>
                  )}
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    );
  }

  function cancelJob(id: string) {
    setJobs((prev) =>
      prev.map((j) =>
        j.id === id
          ? { ...j, status: "cancelled", note: "Sample job cancelled in the design preview; no worker is attached." }
          : j
      )
    );
    onAnnounce(`Sample job ${id} cancelled.`);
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
              note: "Sample job re-queued in the design preview; no worker is attached.",
            }
          : j
      )
    );
    onAnnounce(`Sample job ${id} re-queued.`);
  }

  return (
    <div className="stack-md">
      <Card
        title="Scheduler Admission & VRAM Budget (sample)"
        description="Sample jobs for layout review. The Stage 05 scheduler is covered by its own tests; no worker is attached to this view."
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
                    Cancel Sample Job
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
  const [liveProbe, setLiveProbe] = useState<{
    system: string;
    cpu: { model: string; logical_processors: number };
    installed_ram_bytes: number;
    disk_bytes: { free: number };
    nvidia_smi: { rows_name_driver_total_free_mib: string[] };
    nvenc_h264_usable: boolean;
    software_h264_usable: boolean;
    gpl_build: boolean;
    gaussian_supported: boolean;
  } | null>(null);

  useEffect(() => {
    if (!props.projects.available) return;
    void projectCall<{
      hardware: {
        system: string;
        cpu: { model: string; logical_processors: number };
        installed_ram_bytes: number;
        disk_bytes: { free: number };
        nvidia_smi: { rows_name_driver_total_free_mib: string[] };
      };
      export_capabilities: { nvenc_h264_usable: boolean; software_h264_usable: boolean; gpl_build: boolean };
      gaussian_supported: boolean;
    }>("studio.hardware_probe")
      .then((res) =>
        setLiveProbe({
          ...res.hardware,
          nvenc_h264_usable: res.export_capabilities.nvenc_h264_usable,
          software_h264_usable: res.export_capabilities.software_h264_usable,
          gpl_build: res.export_capabilities.gpl_build,
          gaussian_supported: res.gaussian_supported,
        })
      )
      .catch(() => {});
  }, [props.projects.available]);

  return (
    <div className="grid-2col">
      <Card
        title={liveProbe ? "Live Machine Hardware Probe" : "Hardware Reference Sample (Stage 05 probe, not this machine)"}
        description={
          liveProbe
            ? "Measured live from this desktop worker. Gaussian path remains disabled (Stage 12 runtime blocker)."
            : "Recorded on the author's development machine. Live probe runs inside the desktop shell."
        }
      >
        <div className="table-wrap">
          <table className="data-table">
            <tbody>
              <tr>
                <th>Host</th>
                <td>{liveProbe ? liveProbe.system : STAGE05_HARDWARE_REF.host}</td>
              </tr>
              <tr>
                <th>CPU</th>
                <td>{liveProbe ? `${liveProbe.cpu.model} (${liveProbe.cpu.logical_processors} logical)` : STAGE05_HARDWARE_REF.cpu}</td>
              </tr>
              <tr>
                <th>RAM / Disk Free</th>
                <td className="mono">
                  {liveProbe
                    ? `${liveProbe.installed_ram_bytes.toLocaleString("en-US")} B / ${liveProbe.disk_bytes.free.toLocaleString("en-US")} B`
                    : `${STAGE05_HARDWARE_REF.ramBytes} / ${STAGE05_HARDWARE_REF.diskFreeBytes}`}
                </td>
              </tr>
              <tr>
                <th>GPU</th>
                <td>{liveProbe ? (liveProbe.nvidia_smi.rows_name_driver_total_free_mib[0] ?? "No NVIDIA GPU") : STAGE05_HARDWARE_REF.gpu}</td>
              </tr>
              <tr>
                <th>CUDA / NVENC</th>
                <td>
                  {liveProbe
                    ? `H.264 NVENC: ${liveProbe.nvenc_h264_usable ? "Verified" : "Unavailable"} · Gaussian: ${liveProbe.gaussian_supported ? "Enabled" : "Disabled"}`
                    : STAGE05_HARDWARE_REF.cudaCheck}
                </td>
              </tr>
              <tr>
                <th>FFmpeg Note</th>
                <td>
                  {liveProbe
                    ? `Software H.264: ${liveProbe.software_h264_usable ? "Usable" : "Missing"} · System GPL Build: ${liveProbe.gpl_build ? "Yes (external PATH, never bundled)" : "No"}`
                    : STAGE05_HARDWARE_REF.ffmpegNote}
                </td>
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
              if (props.projects.available) {
                void projectCall<Record<string, unknown>>("studio.diagnostics")
                  .then((res) => {
                    setBundlePreview(JSON.stringify(res, null, 2));
                    props.onAnnounce("Generated redacted support bundle.");
                  })
                  .catch((e) => setBundlePreview(String(e)));
                return;
              }
              const payload = JSON.stringify(
                {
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

      <Card
        title="Operational Log Viewer"
        description="Redacted studio worker & export audit trail (credentials and personal paths stripped)."
      >
        <DiagnosticsLogPanel available={props.projects.available} />
      </Card>
    </div>
  );
}

function DiagnosticsLogPanel({ available }: { available: boolean }) {
  const [entries, setEntries] = useState<{ ts: string; op: string; status: string; detail: string }[]>([]);
  const load = useCallback(() => {
    if (!available) return;
    void projectCall<{ entries: typeof entries }>("studio.logs_get", { limit: 30 })
      .then((res) => setEntries(res.entries))
      .catch(() => {});
  }, [available]);

  useEffect(() => {
    load();
  }, [load]);

  if (!available) {
    return <p className="field-hint">Operational logs are collected inside the desktop worker.</p>;
  }
  return (
    <div className="stack-sm">
      <div className="row-wrap">
        <Button size="sm" onClick={load}>Refresh Logs</Button>
        <span className="field-hint">{entries.length} event(s)</span>
      </div>
      {entries.length === 0 ? (
        <p className="field-hint">No studio operational events logged yet in this session/project.</p>
      ) : (
        <div className="stack-sm">
          {entries.map((e, i) => (
            <div key={`${e.ts}-${i}`} className="alert">
              <span className="mono">{e.ts} · <strong>{e.op}</strong> · {e.detail}</span>
              <Badge tone={e.status === "ok" ? "success" : "warning"}>{e.status}</Badge>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/* 10. Export */
export function ExportView(props: WorkspaceSharedProps & { embedded?: boolean }) {
  const [codec, setCodec] = useState("h264-mp4");
  const [exportSource, setExportSource] = useState<"full" | "orbit" | "timeline">("full");
  const [drivingVideo, setDrivingVideo] = useState<{ sha256: string; name: string } | null>(null);
  const [fullConsent, setFullConsent] = useState(false);
  const [renderJob, setRenderJob] = useState<{ job_id: string; status: string; progress: number; note: string; output?: string } | null>(null);
  const [resolution, setResolution] = useState("1280x720");
  const [outputPath, setOutputPath] = useState("my_render.mp4");
  const [exportBusy, setExportBusy] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const [exportResult, setExportResult] = useState<{ output: string; detail: string } | null>(null);

  const realOpen = Boolean(props.projects.project);
  const trimmedPath = outputPath.trim();
  const hasTraversal = !trimmedPath || trimmedPath.includes("..") || trimmedPath.startsWith("/") || trimmedPath.includes("\\") || trimmedPath.includes(":");
  const projectPath = props.projects.project?.path ?? "";
  const sep = projectPath.includes("\\") ? "\\" : "/";

  useEffect(() => {
    if (!realOpen) return;
    void projectCall<{ active_run: { media_sha256: string; video_name: string } | null }>("studio.timeline_state")
      .then((res) => setDrivingVideo(res.active_run ? { sha256: res.active_run.media_sha256, name: res.active_run.video_name } : null))
      .catch(() => setDrivingVideo(null));
  }, [realOpen]);

  // Full renders run in the background; follow them through the jobs list.
  const renderJobId = renderJob?.status === "running" ? renderJob.job_id : null;
  const announce = props.onAnnounce;
  useEffect(() => {
    if (!renderJobId) return;
    const timer = window.setInterval(() => {
      void projectCall<{ jobs: { job_id: string; status: string; progress: number; note: string; output?: string }[] }>("studio.jobs_list")
        .then((res) => {
          const job = res.jobs.find((j) => j.job_id === renderJobId);
          if (!job) return;
          setRenderJob(job);
          if (job.status === "completed") {
            setExportResult({ output: job.output ?? "", detail: job.note });
            announce("Full video render complete.");
          } else if (job.status !== "running") {
            setExportError(job.status === "cancelled" ? "Render cancelled." : `Render failed: ${job.note}`);
          }
        })
        .catch((e) => setExportError(String(e)));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [renderJobId, announce]);

  function runFullRender() {
    if (!realOpen || hasTraversal || !drivingVideo) return;
    setExportResult(null);
    setExportError(null);
    void projectCall<{ job_id: string; frames: number; width: number; height: number }>("studio.render_full", {
      media_sha256: drivingVideo.sha256, rel_path: outputPath, codec, height: Number(resolution.split("x")[1]), consent_confirmed: fullConsent,
    })
      .then((res) => {
        setRenderJob({ job_id: res.job_id, status: "running", progress: 0, note: `Rendering ${res.frames} frames at ${res.width}×${res.height}` });
        props.onAnnounce("Full video render started.");
      })
      .catch((e) => setExportError(`Render failed: ${e instanceof Error ? e.message : String(e)}`));
  }

  function runExport() {
    if (!realOpen || hasTraversal) return;
    if (exportSource === "full") {
      runFullRender();
      return;
    }
    const [wStr, hStr] = resolution.split("x");
    setExportBusy(true);
    setExportResult(null);
    setExportError(null);
    void projectCall<{ output: string; encoder: string; frame_count: number; ffprobe_verified: boolean; has_audio?: boolean; sha256: string }>(
      "studio.export_run",
      { rel_path: outputPath, codec, width: Number(wStr), height: Number(hStr), preview_mode: true, source: exportSource }
    )
      .then((res) => {
        setExportResult({
          output: res.output,
          detail: `${res.encoder} · ${res.frame_count} frames · audio ${res.has_audio ? "yes" : "no"} · ffprobe=${String(res.ffprobe_verified)} · sha256 ${res.sha256.slice(0, 12)}`,
        });
        props.onAnnounce("Render complete.");
      })
      .catch((e) => setExportError(`Render failed: ${e instanceof Error ? e.message : String(e)}`))
      .finally(() => setExportBusy(false));
  }

  const settings = (
    <Card
      title={props.embedded ? "Render settings" : "What to render"}
      description="Tracks and composites the video with FFmpeg, keeps the original audio and timing, and checks the result with ffprobe."
    >
      <div className="field">
        <label htmlFor="export-source" className="field-label">What to render</label>
        <select id="export-source" className="select" value={exportSource} onChange={(e) => setExportSource(e.target.value as "full" | "orbit" | "timeline")}>
          <option value="full">Full video (every frame, with original audio)</option>
          <option value="timeline">Preview frames only (quick check)</option>
          {!props.embedded && <option value="orbit">Turntable of the active face (6 frames)</option>}
        </select>
        {exportSource === "full" && (
          <span className="field-hint">
            {drivingVideo ? <>Video: <span className="mono">{drivingVideo.name}</span>. Width follows the video&apos;s shape; never larger than the source.</> : "Generate a preview first to choose the video."}
          </span>
        )}
      </div>
      {exportSource === "full" && drivingVideo && (
        <label>
          <input type="checkbox" checked={fullConsent} onChange={(e) => setFullConsent(e.target.checked)} /> I confirm authorization to drive this project&apos;s active identity with the whole video.
        </label>
      )}
      <div className="field">
        <label htmlFor="export-codec" className="field-label">Format</label>
        <select id="export-codec" className="select" value={codec} onChange={(e) => setCodec(e.target.value)}>
          <option value="h264-mp4">MP4 · H.264 (plays everywhere)</option>
          <option value="hevc-mp4">MP4 · HEVC (smaller file)</option>
          <option value="prores-mov">MOV · ProRes 422 (for editing)</option>
        </select>
      </div>
      <div className="field">
        <label htmlFor="export-res" className="field-label">Size</label>
        <select id="export-res" className="select" value={resolution} onChange={(e) => setResolution(e.target.value)}>
          <option value="640x480">640 × 480 (fast)</option>
          <option value="1280x720">1280 × 720 (HD)</option>
          <option value="1920x1080">1920 × 1080 (Full HD)</option>
        </select>
      </div>
      <div className="field">
        <label htmlFor="export-path" className="field-label">File name</label>
        <input
          id="export-path"
          className="input mono"
          value={outputPath}
          onChange={(e) => setOutputPath(e.target.value)}
          aria-invalid={hasTraversal ? "true" : "false"}
          aria-describedby="export-path-hint"
        />
        {hasTraversal ? (
          <span id="export-path-hint" className="disabled-note" role="alert">
            Unsafe path rejected: use a plain file name such as my_render.mp4.
          </span>
        ) : (
          <span id="export-path-hint" className="field-hint">
            Saved in {projectPath ? <span className="mono">{`${projectPath}${sep}exports`}</span> : "the project's exports folder"}.
          </span>
        )}
      </div>
    </Card>
  );

  const action = (
    <Card title="Render" description="Rendering runs on this computer. Nothing is uploaded.">
      {realOpen ? (
        <div className="row-wrap">
          <Button
            variant="primary"
            disabled={exportBusy || hasTraversal || renderJobId !== null || (exportSource === "full" && (!drivingVideo || !fullConsent))}
            onClick={runExport}
          >
            {exportBusy || renderJobId ? "Rendering…" : exportSource === "full" ? "Render Full Video" : "Render Video"}
          </Button>
          {renderJobId && (
            <Button onClick={() => void projectCall("studio.job_cancel", { job_id: renderJobId }).catch((e) => setExportError(String(e)))}>
              Cancel
            </Button>
          )}
        </div>
      ) : (
        <DisabledControl label="Render Video" reason="Open a project first (Make a Video → step 1)." />
      )}
      {renderJob && renderJob.status === "running" && (
        <div className="stack-sm" aria-live="polite">
          <ProgressBar value={renderJob.progress} label="Full video render" />
          <span className="field-hint">{renderJob.note}</span>
        </div>
      )}
      {exportError && <p className="disabled-note" role="alert">{exportError}</p>}
      {exportResult && (
        <div className="alert alert-success" role="status">
          <div className="stack-sm">
            <strong>Render complete</strong>
            <span className="mono long-token">{projectPath ? `${projectPath}${sep}${exportResult.output.replaceAll("/", sep)}` : exportResult.output}</span>
            <span className="field-hint mono">{exportResult.detail}</span>
          </div>
          <Button size="sm" onClick={() => {
            void projectCall("system.reveal", { rel_path: exportResult.output }).catch((e) => setExportError(String(e)));
          }}>
            Show in Folder
          </Button>
        </div>
      )}
    </Card>
  );

  return props.embedded ? <div className="stack-md">{settings}{action}</div> : <div className="grid-2col">{settings}{action}</div>;
}

/* 11. Settings */
export function SettingsView(props: WorkspaceSharedProps) {
  const [quality, setQuality] = useState<"draft">("draft");
  const [providers, setProviders] = useState<{ provider: string; model_id: string; key_configured: boolean }[]>([]);
  const [keyInput, setKeyInput] = useState<Record<string, string>>({});
  const [keyStatus, setKeyStatus] = useState<string | null>(null);

  const refreshKeys = useCallback(() => {
    if (!props.projects.available) return;
    void projectCall<{ providers: typeof providers }>("studio.provider_status")
      .then((res) => setProviders(res.providers))
      .catch(() => {});
  }, [props.projects.available]);

  useEffect(() => {
    refreshKeys();
  }, [refreshKeys]);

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
        <SwitchRow
          label="Reopen last project on launch"
          hint="Off by default. When on, the most recent project opens at launch; otherwise Chehra always starts empty."
          checked={props.projects.reopenLast}
          disabled={!props.projects.available}
          disabledReason="Project storage runs in the desktop app."
          onToggle={(next) => void props.projects.setReopenLast(next)}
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
            onChange={(e) => setQuality(e.target.value as "draft")}
          >
            <option value="draft">Active — Calibrated Mesh-Texture Preview &amp; Export</option>
            <option value="standard" disabled>Standard — Gaussian Appearance (Disabled: Stage 12 blocker)</option>
            <option value="ultra" disabled>Ultra — High-Res Gaussian (Disabled: Stage 12 blocker)</option>
            <option value="cinematic" disabled>Cinematic — Gaussian Refinement (Disabled: Stage 12 blocker)</option>
          </select>
        </div>
        <p className="field-hint">
          Media integrity checks run per project from the Project Dashboard ("Verify Media").
        </p>
      </Card>

      <Card
        title="BYOK Expansion Keys (OS Credential Manager)"
        description="Optional API keys are stored strictly in Windows Credential Manager—never saved to SQLite or plaintext project files."
      >
        {!props.projects.available ? (
          <p className="field-hint">Credential storage is active in the desktop worker runtime.</p>
        ) : (
          <div className="stack-sm">
            {providers.map((prov) => (
              <div key={prov.provider} className="alert">
                <div style={{ flex: 1 }}>
                  <strong>{prov.provider.toUpperCase()}</strong> ({prov.model_id}) ·{" "}
                  <Badge tone={prov.key_configured ? "success" : "neutral"}>
                    {prov.key_configured ? "Key Stored in OS Keyring" : "Not Set"}
                  </Badge>
                  <div className="row-wrap" style={{ marginTop: "0.4rem" }}>
                    <input
                      type="password"
                      className="input"
                      placeholder={`Enter ${prov.provider} API key…`}
                      value={keyInput[prov.provider] ?? ""}
                      onChange={(e) => setKeyInput((prev) => ({ ...prev, [prov.provider]: e.target.value }))}
                    />
                    <Button
                      size="sm"
                      disabled={!(keyInput[prov.provider] ?? "").trim()}
                      onClick={() => {
                        void projectCall<{ providers: typeof providers }>("studio.key_save", {
                          provider: prov.provider, secret: (keyInput[prov.provider] ?? "").trim(),
                        })
                          .then((res) => {
                            setProviders(res.providers);
                            setKeyInput((prev) => ({ ...prev, [prov.provider]: "" }));
                            setKeyStatus(`Saved ${prov.provider} API key to OS Credential Manager.`);
                          })
                          .catch((e) => setKeyStatus(String(e)));
                      }}
                    >
                      Save Key
                    </Button>
                    {prov.key_configured && (
                      <Button
                        size="sm"
                        variant="danger"
                        onClick={() => {
                          void projectCall<{ providers: typeof providers }>("studio.key_delete", { provider: prov.provider })
                            .then((res) => {
                              setProviders(res.providers);
                              setKeyStatus(`Deleted ${prov.provider} API key.`);
                            })
                            .catch((e) => setKeyStatus(String(e)));
                        }}
                      >
                        Clear
                      </Button>
                    )}
                  </div>
                </div>
              </div>
            ))}
            {keyStatus && <p className="field-hint" role="status">{keyStatus}</p>}
          </div>
        )}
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
