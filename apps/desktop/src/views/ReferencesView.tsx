import { useEffect, useRef, useState } from "react";
import { Button, Card } from "../components/Primitives";
import { Field, pickPath } from "./ProjectPanels";
import { projectCall, type ProjectStatus } from "../project/api";

type PlanItem = { view: string; status: string; kind: string; action: string; note: string | null };
type Plan = { views: { view: string; count: number; status: string }[]; next: PlanItem[]; redundant: string[]; unmeasured: number };
type ReferenceSet = {
  consent: { subject: string; date: string; original_hashes: string[] } | null;
  coverage: Record<string, number>;
  removable_imports: number;
  plan: Plan;
  duplicates: number;
  items: { id: number; name: string; state: string; reason: string | null; advice: string | null; video: boolean; hand_occlusion_checked?: boolean | null }[];
};
type Candidate = { box: number[] | null; yaw: number | null; pitch?: number | null; reason: string | null; advice?: string | null; warnings?: string[]; landmark_confidence: number | null; detection_confidence?: number | null };
type Detail = { preview: string; frame_count: number; faces: Candidate[]; reason: string | null };
type Update = { reference: ReferenceSet; project: ProjectStatus };

export function ReferencesView({ onProject, onDone }: { onProject: (project: ProjectStatus) => void; onDone?: () => void }) {
  const [data, setData] = useState<ReferenceSet | null>(null);
  const [source, setSource] = useState("");
  const [subject, setSubject] = useState("");
  const [consent, setConsent] = useState(false);
  const [removeImports, setRemoveImports] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selection, setSelection] = useState<{ id: number; frame: number; detail: Detail } | null>(null);
  const [face, setFace] = useState<number | null>(null);
  const [rigName, setRigName] = useState("reconstructed_rig");
  const [rigMode, setRigMode] = useState<"calibrated" | "parametric">("calibrated");
  const [reconStatus, setReconStatus] = useState<string | null>(null);
  const [expProvider, setExpProvider] = useState<"openai" | "gemini">("openai");
  const [expBudget, setExpBudget] = useState("2.50");
  const [expConsent, setExpConsent] = useState(false);
  const [expOffline, setExpOffline] = useState(true);
  const [expCands, setExpCands] = useState<{ cache_key: string; target_yaw_deg: number; target_pitch_deg: number; provider: string; status: string; cost_usd: number }[]>([]);
  const [expStatus, setExpStatus] = useState<string | null>(null);
  const alert = useRef<HTMLParagraphElement>(null);

  useEffect(() => {
    let active = true;
    void projectCall<ReferenceSet>("reference.status").then(
      (value) => { if (active) setData(value); },
      (failure: unknown) => { if (active) setError(String(failure)); },
    );
    void projectCall<{ candidates: typeof expCands }>("studio.expand_status")
      .then((res) => { if (active) setExpCands(res.candidates); })
      .catch(() => {});
    return () => { active = false; };
  }, []);
  useEffect(() => { if (error) alert.current?.focus(); }, [error]);

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try { await work(); }
    catch (failure) { setError(failure instanceof Error ? failure.message : String(failure)); }
    finally { setBusy(false); }
  }

  function update(value: Update) {
    setData(value.reference);
    onProject(value.project);
  }

  async function select(id: number, frame = 0) {
    const detail = await projectCall<Detail>("reference.detail", { item_id: id, frame });
    setFace(null);
    setSelection({ id, frame, detail });
  }

  return (
    <div className="stack-md">
      <Card title="Reference capture" description="Prepare one image, five views or a dense capture set for local review.">
        {error && <p ref={alert} role="alert" tabIndex={-1}>{error}</p>}
        {!data ? <p role="status">Reference capture status unavailable until the project responds.</p> : !data.consent ? (
          <form className="stack-sm" onSubmit={(event) => {
            event.preventDefault();
            void run(async () => update(await projectCall<Update>("reference.ingest", {
              source, subject, scope: "local_reference_analysis", confirmed: consent,
            })));
          }}>
            <Field id="ref-subject" label="Authorized subject label" value={subject} onChange={setSubject} />
            <Field id="ref-source" label="Photos or video of the person (a file, or a folder of photos)" value={source} onChange={setSource}
              browse={{ kind: "file", accept: "media", title: "Choose a reference photo or video" }}
              hint="Clear, well-lit shots work best: front, both sides, slightly up and down." />
            <div className="row-wrap">
              <Button type="button" size="sm" disabled={busy} onClick={() => void run(async () => {
                const folder = await pickPath({ kind: "folder", title: "Choose a folder of reference photos" });
                if (folder) setSource(folder);
              })}>Choose a Folder of Photos…</Button>
            </div>
            <label><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} /> I have permission to analyze the people in these reference files locally.</label>
            <Button type="submit" variant="primary" disabled={busy || !source.trim() || !subject.trim() || !consent}>Import References</Button>
          </form>
        ) : (
          <div className="stack-sm">
            <p>Consent recorded for {data.consent.subject}. {data.consent.original_hashes.length} original files bound to this project.</p>
            {data.removable_imports > 0 ? (
              <label><input type="checkbox" checked={removeImports} disabled={busy}
                onChange={(event) => setRemoveImports(event.target.checked)} /> Also remove the {data.removable_imports} media files imported by this reference set from the project.</label>
            ) : <p>No imports are tracked for removal in this reference set.</p>}
            <Button disabled={busy} onClick={() => {
              const prompt = removeImports
                ? "Clear this reference set and remove its newly imported media from the project? Save and close to finalize. Source files will be kept."
                : "Clear this reference set? Imported originals will stay in Project Dashboard.";
              if (!window.confirm(prompt)) return;
              void run(async () => {
                update(await projectCall<Update>("reference.clear", { confirmed: true, remove_imports: removeImports }));
                setRemoveImports(false);
                setSelection(null);
                setConsent(false);
              });
            }}>Clear Reference Set</Button>
          </div>
        )}
      </Card>
      {data?.consent && (
        <>
          <Card title="Angle coverage" description="Counts include only confirmed references. Left and right refer to the image.">
            <ul className="stack-sm">
              {Object.entries(data.coverage).map(([bin, count]) => <li key={bin}>{bin} · {count} accepted</li>)}
            </ul>
          </Card>
          <Card title="Next views to capture" description="Real photos come first. A mirrored side is only an estimate and never counts as coverage.">
            {data.plan.next.length === 0 ? <p role="status">All required views are covered.</p> : (
              <ol className="stack-sm">
                {data.plan.next.map((item) => (
                  <li key={item.view}>
                    <strong>{item.view}</strong> · {item.status === "inferred" ? "inferred, not observed" : item.kind === "optional" ? "optional" : "not captured"}. {item.action}
                    {item.note ? ` ${item.note}` : ""}
                  </li>
                ))}
              </ol>
            )}
            <p>Observed views: {data.plan.views.filter((v) => v.status === "observed").length} of {data.plan.views.length}.
              {data.duplicates > 0 ? ` ${data.duplicates} repeated file or frame ignored.` : ""}
              {data.plan.redundant.length > 0 ? ` Enough samples: ${data.plan.redundant.join(", ")}.` : ""}
              {data.plan.unmeasured > 0 ? ` ${data.plan.unmeasured} accepted sample without a measured pitch is not counted.` : ""}</p>
          </Card>
          <Card title="Reference review">
            <ul className="stack-sm">
              {data.items.map((item) => (
                <li key={item.id}>
                  <div className="row-wrap">
                    <strong>{item.name}</strong><span>{item.state}{item.reason ? ` · ${item.reason}` : ""}{item.advice ? `. ${item.advice}` : ""}
                      {item.hand_occlusion_checked === true ? " · Hand-occlusion check active" : item.hand_occlusion_checked === false ? " · Hand-occlusion check inactive (inspect manually)" : ""}</span>
                    {item.state === "ready" && <Button disabled={busy} onClick={() => void run(async () => {
                      update(await projectCall<Update>("reference.analyze", { item_id: item.id }));
                    })}>Analyze</Button>}
                    {(item.state === "review" || (item.video && item.state === "accepted")) && <Button disabled={busy} onClick={() => void run(() => select(item.id))}>Review Faces</Button>}
                  </div>
                </li>
              ))}
            </ul>
            {selection && (
              <div className="stack-sm">
                <p>Sample frame {selection.frame + 1} of {selection.detail.frame_count}</p>
                <div className="row-wrap">
                  <Button disabled={busy || selection.frame === 0} onClick={() => void run(() => select(selection.id, selection.frame - 1))}>Previous Frame</Button>
                  <Button disabled={busy || selection.frame + 1 >= selection.detail.frame_count} onClick={() => void run(() => select(selection.id, selection.frame + 1))}>Next Frame</Button>
                </div>
                <div className="reference-preview">
                  <img src={selection.detail.preview} alt="Normalized frame with numbered detected faces" />
                  <svg aria-hidden="true" viewBox="0 0 100 100" preserveAspectRatio="none">
                    {selection.detail.faces.map(({ box }, index) => box && (
                      <g key={index}>
                        <rect x={box[0] * 100} y={box[1] * 100} width={(box[2] - box[0]) * 100}
                          height={(box[3] - box[1]) * 100} fill="none" stroke="white" strokeWidth="0.75" />
                        <text x={box[0] * 100 + 1} y={box[1] * 100 + 6} fontSize="6" fill="white"
                          stroke="#111" strokeWidth="0.2">{index + 1}</text>
                      </g>
                    ))}
                  </svg>
                </div>
                {selection.detail.reason && <p>{selection.detail.reason}</p>}
                <fieldset disabled={busy}>
                  <legend>Select the authorized subject</legend>
                  {selection.detail.faces.map((candidate, index) => (
                    <label key={index} className="field-label">
                      <input type="radio" name="reference-face" checked={face === index} disabled={Boolean(candidate.reason)}
                      onChange={() => setFace(index)} /> Face {index + 1} · yaw {candidate.yaw ?? "unavailable"} · pitch {candidate.pitch ?? "unavailable"} · detection confidence {candidate.detection_confidence ?? "unavailable"} · landmark confidence {candidate.landmark_confidence ?? "unavailable"}
                      {candidate.reason ? ` · ${candidate.reason}. ${candidate.advice ?? ""}` : ""}
                      {candidate.warnings?.length ? ` · Note: ${candidate.warnings.join("; ")}` : ""}
                    </label>
                  ))}
                </fieldset>
                <div className="row-wrap">
                  <Button variant="primary" disabled={busy || face === null} onClick={() => void run(async () => {
                    update(await projectCall<Update>("reference.review", {
                      item_id: selection.id, frame: selection.frame, face, same_subject: true,
                    }));
                    setSelection(null);
                  })}>Confirm Same Subject</Button>
                  <Button disabled={busy} onClick={() => void run(async () => {
                    update(await projectCall<Update>("reference.review", { item_id: selection.id, same_subject: false }));
                    setSelection(null);
                  })}>Reject Reference</Button>
                </div>
              </div>
            )}
            {busy && <p role="status">Working locally.</p>}
          </Card>
        </>
      )}
      {data && (
        <div className="grid-2col">
          <Card title="3D Identity Reconstruction" description="Builds and activates a persistent .faceset3d identity for 3D Viewport, Timeline, and Export.">
            <div className="field">
              <label htmlFor="recon-name" className="field-label">Identity Package Name</label>
              <input id="recon-name" className="input" value={rigName} onChange={(e) => setRigName(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="recon-mode" className="field-label">Reconstruction Mode</label>
              <select id="recon-mode" className="select" value={rigMode} onChange={(e) => setRigMode(e.target.value as "calibrated" | "parametric")}>
                <option value="calibrated">Calibrated Metric Rig (Local Ready)</option>
                <option value="parametric">Parametric Head Fit (Requires Signed chehra-head + Confirmed Faces)</option>
              </select>
            </div>
            <Button
              variant="primary"
              disabled={busy || !rigName.trim()}
              onClick={() => void run(async () => {
                const res = await projectCall<{ exported: string; active: string; size: number }>("studio.reconstruct_id", { name: rigName, mode: rigMode });
                setReconStatus(`Activated ${res.exported} (${res.size.toLocaleString("en-US")} bytes). This is now the active face.`);
              })}
            >
              Reconstruct &amp; Activate 3D Identity
            </Button>
            {reconStatus && <p className="field-hint" role="status">{reconStatus}</p>}
            {reconStatus && onDone && <Button onClick={onDone}>Continue in Make a Video</Button>}
          </Card>

          <Card title="Optional 5-Angle Expansion" description="Off by default. Synthesizes missing pose views using explicit upload consent, budget cap, and local cache.">
            <div className="row-wrap">
              <div className="field" style={{ flex: 1 }}>
                <label htmlFor="exp-provider" className="field-label">Provider</label>
                <select id="exp-provider" className="select" value={expProvider} onChange={(e) => setExpProvider(e.target.value as "openai" | "gemini")}>
                  <option value="openai">OpenAI (gpt-image-1)</option>
                  <option value="gemini">Google Gemini (gemini-2.5-flash-image)</option>
                </select>
              </div>
              <div className="field" style={{ flex: 1 }}>
                <label htmlFor="exp-budget" className="field-label">USD Budget Cap</label>
                <input id="exp-budget" className="input mono" value={expBudget} onChange={(e) => setExpBudget(e.target.value)} />
              </div>
            </div>
            <label><input type="checkbox" checked={expConsent} onChange={(e) => setExpConsent(e.target.checked)} /> I explicitly consent to sending reference crops to this selected provider.</label>
            <label><input type="checkbox" checked={expOffline} onChange={(e) => setExpOffline(e.target.checked)} /> Offline / Cache-Only (zero outbound network)</label>
            <Button
              disabled={busy || !expConsent}
              onClick={() => void run(async () => {
                const res = await projectCall<{ generated: number; spent_usd: number; candidates: typeof expCands }>("studio.expand_missing", {
                  provider: expProvider, budget_usd: Number(expBudget) || 2.5, preset: 39, consent_confirmed: expConsent, offline_mode: expOffline, max_bins: 2,
                });
                setExpCands(res.candidates);
                setExpStatus(`Generated ${res.generated} candidate(s) · Spent $${res.spent_usd.toFixed(2)}`);
              })}
            >
              Expand Missing Angles
            </Button>
            {expStatus && <p className="field-hint" role="status">{expStatus}</p>}
            {expCands.length > 0 && (
              <div className="stack-sm">
                {expCands.map((c) => (
                  <div key={c.cache_key} className="alert">
                    <span>Yaw {c.target_yaw_deg}° / Pitch {c.target_pitch_deg}° · {c.provider} · {c.status}</span>
                    <div className="row-wrap">
                      <Button size="sm" onClick={() => void run(async () => {
                        const r = await projectCall<{ candidates: typeof expCands }>("studio.expand_decide", { cache_key: c.cache_key, decision: "approved" });
                        setExpCands(r.candidates);
                      })}>Approve</Button>
                      <Button size="sm" variant="danger" onClick={() => void run(async () => {
                        const r = await projectCall<{ candidates: typeof expCands }>("studio.expand_decide", { cache_key: c.cache_key, decision: "rejected", reason: "Rejected by user" });
                        setExpCands(r.candidates);
                      })}>Reject</Button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
