import { useCallback, useEffect, useState, type ReactNode } from "react";
import { projectCall } from "../project/api";
import { Badge, Button } from "../components/Primitives";
import { IconCheck } from "../components/Icons";
import { PREVIEW_PROJECT } from "../data/studioData";
import { Field, NewProjectCard, RecentProjectsCard, StatusLine } from "./ProjectPanels";
import { ExportView, TimelineView, type WorkspaceSharedProps } from "./WorkspaceViews";

type Faceset = { name: string; filename: string; size: number; active?: boolean };
type Video = { sha256: string; name: string; size: number };
type StepState = "done" | "current" | "locked";

const STEPS = [
  { title: "Project", blurb: "A folder that keeps your face, videos and renders together." },
  { title: "Face", blurb: "The identity (.faceset3d) that will appear in the video." },
  { title: "Video", blurb: "The clip whose movement and audio drive the face." },
  { title: "Preview", blurb: "Check the result frame by frame before rendering." },
  { title: "Render", blurb: "Save the result as a video file." },
] as const;

function Step({
  n,
  state,
  summary,
  lockedReason,
  onChange,
  expanded,
  children,
}: {
  n: number;
  state: StepState;
  summary?: ReactNode;
  lockedReason: string;
  onChange?: () => void;
  expanded: boolean;
  children: ReactNode;
}) {
  const spec = STEPS[n - 1];
  return (
    <section id={`step-${n}`} className="guide-step" data-state={state} aria-labelledby={`step-${n}-title`}>
      <header className="guide-step-header">
        <span className="guide-step-num" aria-hidden="true">
          {state === "done" ? <IconCheck size={16} /> : n}
        </span>
        <div className="guide-step-heading">
          <h2 id={`step-${n}-title`} className="guide-step-title">
            Step {n}: {spec.title}
            <span className="sr-only">{state === "done" ? " (done)" : state === "current" ? " (current step)" : " (locked)"}</span>
          </h2>
          <p className="card-desc">
            {state === "locked" ? lockedReason : state === "done" && summary && !expanded ? summary : spec.blurb}
          </p>
        </div>
        {state === "done" && onChange && (
          <Button size="sm" aria-expanded={expanded} aria-controls={`step-${n}-body`} onClick={onChange}>
            {expanded ? "Done" : "Change"}
          </Button>
        )}
      </header>
      {state !== "locked" && expanded && (
        <div id={`step-${n}-body`} className="guide-step-body">
          {children}
        </div>
      )}
    </section>
  );
}

export function MakeVideoView(props: WorkspaceSharedProps) {
  const controller = props.projects;
  const project = controller.project;
  const [facesets, setFacesets] = useState<Faceset[]>([]);
  const [videos, setVideos] = useState<Video[]>([]);
  const [hasPreview, setHasPreview] = useState(false);
  const [facesetPath, setFacesetPath] = useState("");
  const [videoPath, setVideoPath] = useState("");
  const [busy, setBusy] = useState(false);
  const [stepError, setStepError] = useState<{ step: number; message: string } | null>(null);
  const [open, setOpen] = useState<Record<number, boolean>>({});

  const refresh = useCallback(async () => {
    if (!project) {
      setFacesets([]);
      setVideos([]);
      setHasPreview(false);
      return;
    }
    try {
      const [fs, tl] = await Promise.all([
        projectCall<{ identities: Faceset[] }>("studio.faceset_list"),
        projectCall<{ videos: Video[]; active_run: { frames: unknown[] } | null }>("studio.timeline_state"),
      ]);
      setFacesets(fs.identities);
      setVideos(tl.videos);
      setHasPreview(Boolean(tl.active_run && tl.active_run.frames.length > 0));
    } catch (failure) {
      setStepError({ step: 2, message: failure instanceof Error ? failure.message : String(failure) });
    }
  }, [project?.project_id, project?.media_count]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function act(step: number, work: () => Promise<void>) {
    setBusy(true);
    setStepError(null);
    try {
      await work();
      await refresh();
    } catch (failure) {
      setStepError({ step, message: failure instanceof Error ? failure.message : String(failure) });
    } finally {
      setBusy(false);
    }
  }

  const activeFace = facesets.find((f) => f.active);
  const done = [Boolean(project), Boolean(activeFace), videos.length > 0, hasPreview, false];
  const current = done.findIndex((d) => !d) + 1;
  const stateOf = (n: number): StepState => (done[n - 1] ? "done" : n === current ? "current" : "locked");
  // Done setup steps collapse to a summary; Preview and Render stay open once reached.
  const expanded = (n: number) => (n >= 4 ? n <= current || done[n - 1] : stateOf(n) === "current" || Boolean(open[n]));
  const toggle = (n: number) => setOpen((o) => ({ ...o, [n]: !o[n] }));
  const errorFor = (n: number) =>
    stepError?.step === n ? <p className="disabled-note" role="alert">{stepError.message}</p> : null;

  return (
    <div className="stack-md">
      <nav aria-label="Progress">
        <ol className="guide-stepper">
          {STEPS.map((spec, i) => (
            <li key={spec.title} data-state={stateOf(i + 1)} aria-current={current === i + 1 ? "step" : undefined}>
              <a href={`#step-${i + 1}`}>
                <span className="guide-step-num" aria-hidden="true">
                  {done[i] ? <IconCheck size={14} /> : i + 1}
                </span>
                <span>{spec.title}</span>
              </a>
            </li>
          ))}
        </ol>
      </nav>

      <Step n={1} state={stateOf(1)} expanded={expanded(1)} onChange={() => toggle(1)} lockedReason=""
        summary={project && (
          <>
            Project: <strong>{project.name}</strong> <Badge tone={project.dirty ? "warning" : "success"}>{project.dirty ? "Unsaved" : "Saved"}</Badge>{" "}
            {project.dirty && <Button size="sm" variant="primary" disabled={controller.busy} onClick={() => void controller.save()}>Save Project</Button>}
          </>
        )}>
        {project ? (
          <div className="stack-sm">
            <p>Project: <strong>{project.name}</strong> · <span className="mono long-token">{project.path}</span></p>
            <div className="row-wrap">
              <Button variant="primary" disabled={controller.busy || !project.dirty} onClick={() => void controller.save()}>Save</Button>
              <Button disabled={controller.busy} onClick={() => props.onNavigate("dashboard")}>Manage in Project Dashboard</Button>
              <Button disabled={controller.busy} onClick={() => void controller.requestClose()}>Close Project</Button>
            </div>
            {controller.unsavedPrompt && (
              <div className="alert" role="alertdialog" aria-label="Unsaved changes">
                <span><strong>Unsaved changes.</strong> Save them before closing, or discard them.</span>
                <div className="row-wrap">
                  <Button variant="primary" size="sm" onClick={() => void controller.closeProject(false)}>Save and Close</Button>
                  <Button variant="danger" size="sm" onClick={() => void controller.closeProject(true)}>Discard and Close</Button>
                  <Button size="sm" onClick={controller.cancelClose}>Keep Editing</Button>
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="grid-2col">
            <NewProjectCard controller={controller} />
            <RecentProjectsCard
              controller={controller}
              previewName={PREVIEW_PROJECT.name}
              previewActive={props.activeProject?.id === PREVIEW_PROJECT.id}
              onOpenPreview={() => props.onSelectProject(PREVIEW_PROJECT)}
            />
          </div>
        )}
        <StatusLine controller={controller} />
      </Step>

      <Step n={2} state={stateOf(2)} expanded={expanded(2)} onChange={() => toggle(2)}
        lockedReason="Create or open a project first."
        summary={activeFace && <>Active face: <strong>{activeFace.filename}</strong></>}>
        {facesets.length > 0 && (
          <fieldset className="stack-sm" disabled={busy}>
            <legend className="field-label">Faces in this project</legend>
            {facesets.map((f) => (
              <div key={f.filename} className="alert">
                <span><strong>{f.filename}</strong> <span className="field-hint mono">{f.size.toLocaleString("en-US")} bytes</span></span>
                {f.active ? (
                  <Badge tone="success">Active</Badge>
                ) : (
                  <Button size="sm" onClick={() => void act(2, async () => {
                    await projectCall("studio.faceset_activate", { name: f.name });
                  })}>Use This Face</Button>
                )}
              </div>
            ))}
          </fieldset>
        )}
        <div className="grid-2col">
          <form className="card stack-sm" onSubmit={(event) => {
            event.preventDefault();
            void act(2, async () => {
              await projectCall("studio.faceset_import", { source_path: facesetPath.trim(), activate: true });
              setFacesetPath("");
            });
          }}>
            <h3 className="card-title">I have a .faceset3d file</h3>
            <Field id="studio-faceset-path" label=".faceset3d file" value={facesetPath} onChange={setFacesetPath}
              placeholder="C:\path\to\face.faceset3d" disabled={busy}
              browse={{ kind: "file", accept: "faceset", title: "Choose a .faceset3d face" }} />
            <div className="row-wrap">
              <Button type="submit" variant="primary" disabled={busy || !facesetPath.trim()}>Import and Use</Button>
            </div>
          </form>
          <div className="card stack-sm">
            <h3 className="card-title">Build a face from photos</h3>
            <p className="card-desc">
              In Faceset Studio: import photos or a video of the person, confirm it is them, then select
              <strong> Reconstruct &amp; Activate 3D Identity</strong>. Come back here when it says “Activated”.
            </p>
            <div className="row-wrap">
              <Button onClick={() => props.onNavigate("faceset")}>Open Faceset Studio</Button>
            </div>
          </div>
        </div>
        {errorFor(2)}
      </Step>

      <Step n={3} state={stateOf(3)} expanded={expanded(3)} onChange={() => toggle(3)}
        lockedReason="Choose a face first."
        summary={videos.length > 0 && <>{videos.length === 1 ? "Video" : `${videos.length} videos`}: <strong>{videos.map((v) => v.name).join(", ")}</strong></>}>
        <form className="stack-sm" onSubmit={(event) => {
          event.preventDefault();
          void act(3, async () => {
            await controller.importMedia(videoPath.trim());
            setVideoPath("");
          });
        }}>
          <Field id="studio-video-path" label="Video file (MP4, MOV, MKV…)" value={videoPath} onChange={setVideoPath}
            placeholder="C:\Footage\clip.mp4" disabled={busy || controller.busy}
            browse={{ kind: "file", accept: "video", title: "Choose the driving video" }}
            hint="The video is copied into the project, and its audio is kept in the render." />
          <div className="row-wrap">
            <Button type="submit" variant="primary" disabled={busy || controller.busy || !videoPath.trim()}>Add Video</Button>
          </div>
        </form>
        {videos.length > 0 && (
          <ul className="stack-sm" aria-label="Videos in this project">
            {videos.map((v) => <li key={v.sha256}>{v.name} <span className="field-hint mono">{v.size.toLocaleString("en-US")} bytes</span></li>)}
          </ul>
        )}
        {errorFor(3)}
        <StatusLine controller={controller} />
      </Step>

      <Step n={4} state={stateOf(4)} expanded={expanded(4)} lockedReason="Add a video first.">
        <TimelineView {...props} embedded onProcessed={() => void refresh()} />
      </Step>

      <Step n={5} state={stateOf(5)} expanded={expanded(5)} lockedReason="Generate a preview first.">
        <ExportView {...props} embedded />
      </Step>
    </div>
  );
}
