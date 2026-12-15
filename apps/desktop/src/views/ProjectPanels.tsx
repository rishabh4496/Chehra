import { useState } from "react";
import { Badge, Button, Card, DisabledControl } from "../components/Primitives";
import { desktopAvailable, projectCall } from "../project/api";
import type { ProjectController } from "../project/useProjectController";

const DESKTOP_ONLY = "Project storage runs in the desktop app; this browser preview cannot read or write files.";

export type BrowseSpec = { kind: "file" | "folder"; accept?: "any" | "video" | "image" | "media" | "faceset"; title?: string };

/** Opens the native file dialog on this computer through the local worker; resolves null on cancel. */
export async function pickPath(spec: BrowseSpec): Promise<string | null> {
  const res = await projectCall<{ path: string | null }>("system.pick_path", {
    kind: spec.kind,
    accept: spec.accept ?? "any",
    title: spec.title ?? "",
  });
  return res.path;
}

export function Field({
  id,
  label,
  value,
  onChange,
  placeholder,
  disabled,
  browse,
  hint,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (next: string) => void;
  placeholder?: string;
  disabled?: boolean;
  browse?: BrowseSpec;
  hint?: string;
}) {
  const [picking, setPicking] = useState(false);
  const [pickError, setPickError] = useState<string | null>(null);
  const hintId = hint || pickError ? `${id}-hint` : undefined;
  const input = (
    <input
      id={id}
      className="input"
      value={value}
      placeholder={placeholder}
      disabled={disabled}
      aria-describedby={hintId}
      onChange={(event) => onChange(event.target.value)}
    />
  );
  return (
    <div className="field">
      <label htmlFor={id} className="field-label">
        {label}
      </label>
      {browse ? (
        <div className="input-with-action">
          {input}
          <Button
            type="button"
            disabled={disabled || picking || !desktopAvailable()}
            aria-label={`Browse for ${label}`}
            onClick={() => {
              setPicking(true);
              setPickError(null);
              pickPath(browse)
                .then((path) => { if (path) onChange(path); })
                .catch((failure: unknown) => setPickError(failure instanceof Error ? failure.message : String(failure)))
                .finally(() => setPicking(false));
            }}
          >
            {picking ? "Waiting…" : "Browse…"}
          </Button>
        </div>
      ) : input}
      {(hint || pickError) && (
        <span id={hintId} className={pickError ? "disabled-note" : "field-hint"} role={pickError ? "alert" : undefined}>
          {pickError ?? hint}
        </span>
      )}
    </div>
  );
}

export function StatusLine({ controller }: { controller: ProjectController }) {
  return (
    <>
      {controller.error && (
        <p className="disabled-note" role="alert">
          {controller.error}
        </p>
      )}
      {controller.notice && (
        <p className="field-hint" role="status" aria-live="polite">
          {controller.notice}
        </p>
      )}
    </>
  );
}

export function NewProjectCard({ controller }: { controller: ProjectController }) {
  const [parent, setParent] = useState("");
  const [name, setName] = useState("");
  const location = parent || controller.defaultParent;
  if (!controller.available) {
    return (
      <Card title="New Project" description="Creates an isolated project folder; nothing opens automatically.">
        <DisabledControl label="Create Local Project" reason={DESKTOP_ONLY} />
      </Card>
    );
  }
  const blocked = controller.busy || Boolean(controller.project);
  return (
    <Card title="New Project" description="Creates an isolated project folder; nothing opens automatically.">
      <form
        className="stack-sm"
        onSubmit={(event) => {
          event.preventDefault();
          void controller.create(location, name);
        }}
      >
        <Field id="new-project-parent" label="Save the project in this folder" value={location} onChange={setParent} browse={{ kind: "folder", title: "Choose where to save the project" }} />
        <Field id="new-project-name" label="Project name" value={name} onChange={setName} placeholder="e.g., Interview Rig" />
        <div className="row-wrap">
          <Button type="submit" variant="primary" disabled={blocked || !name.trim()}>
            Create Local Project
          </Button>
        </div>
        {controller.project && (
          <p className="field-hint">Close the current project before creating another.</p>
        )}
      </form>
    </Card>
  );
}

export function RecentProjectsCard({
  controller,
  previewName,
  previewActive,
  onOpenPreview,
}: {
  controller: ProjectController;
  previewName: string;
  previewActive: boolean;
  onOpenPreview: () => void;
}) {
  const [path, setPath] = useState("");
  const locked = controller.busy || Boolean(controller.project);
  return (
    <Card title="Recent Projects" description="Opened only when you choose; never reopened automatically unless you opt in under Settings.">
      <div className="stack-sm">
        {!controller.available && <p className="field-hint">{DESKTOP_ONLY}</p>}
        {controller.available && controller.recent.length === 0 && (
          <p className="field-hint">No recent projects yet.</p>
        )}
        {controller.recent.map((item) => (
          <div key={item.path} className="alert">
            <div className="stack-sm">
              <strong>{item.name}</strong>
              <span className="field-hint mono long-token">{item.path}</span>
              {!item.exists && <Badge tone="warning">Folder not found</Badge>}
            </div>
            <div className="row-wrap">
              <Button size="sm" disabled={locked || !item.exists} onClick={() => void controller.open(item.path)}>
                Open
              </Button>
              <Button size="sm" variant="ghost" disabled={controller.busy} onClick={() => void controller.removeRecent(item.path)}>
                Remove from list
              </Button>
            </div>
          </div>
        ))}
        {controller.available && (
          <form
            className="stack-sm"
            onSubmit={(event) => {
              event.preventDefault();
              void controller.open(path);
            }}
          >
            <Field id="open-project-path" label="Open an existing project folder (.chehra)" value={path} onChange={setPath} browse={{ kind: "folder", title: "Choose a .chehra project folder" }} />
            <div className="row-wrap">
              <Button type="submit" disabled={locked || !path.trim()}>
                Open Project Folder
              </Button>
            </div>
          </form>
        )}
        <div className="alert">
          <div className="stack-sm">
            <strong>{previewName}</strong>
            <span className="field-hint">Sample data for design review only.</span>
          </div>
          <Button size="sm" disabled={Boolean(controller.project)} onClick={onOpenPreview}>
            {previewActive ? "Active" : "Open Preview"}
          </Button>
        </div>
      </div>
    </Card>
  );
}

export function ActiveProjectCard({ controller }: { controller: ProjectController }) {
  const project = controller.project;
  const [importPath, setImportPath] = useState("");
  const [copyParent, setCopyParent] = useState("");
  const [copyName, setCopyName] = useState("");
  const [saveAsOpen, setSaveAsOpen] = useState(false);
  if (!project) return null;
  return (
    <Card
      elevated
      title={`Project: ${project.name}`}
      description={project.path}
      actions={<Badge tone={project.dirty ? "warning" : "success"}>{project.dirty ? "Unsaved changes" : "Saved"}</Badge>}
    >
      <div className="stack-md">
        <div className="row-wrap">
          <Button variant="primary" disabled={controller.busy || !project.dirty} onClick={() => void controller.save()}>
            Save
          </Button>
          <Button disabled={controller.busy} aria-expanded={saveAsOpen} onClick={() => setSaveAsOpen((open) => !open)}>
            Save As…
          </Button>
          <Button disabled={controller.busy} onClick={() => void controller.requestClose()}>
            Close Project
          </Button>
        </div>

        {controller.unsavedPrompt && (
          <div className="alert" role="alertdialog" aria-label="Unsaved changes">
            <span>
              <strong>Unsaved changes.</strong> Save them before closing, or discard them.
            </span>
            <div className="row-wrap">
              <Button variant="primary" size="sm" onClick={() => void controller.closeProject(false)}>
                Save and Close
              </Button>
              <Button variant="danger" size="sm" onClick={() => void controller.closeProject(true)}>
                Discard and Close
              </Button>
              <Button size="sm" onClick={controller.cancelClose}>
                Keep Editing
              </Button>
            </div>
          </div>
        )}

        {saveAsOpen && (
          <form
            className="stack-sm"
            onSubmit={(event) => {
              event.preventDefault();
              void controller.saveAs(copyParent || controller.defaultParent, copyName).then(() => setSaveAsOpen(false));
            }}
          >
            <Field id="save-as-parent" label="Save a copy in this folder" value={copyParent || controller.defaultParent} onChange={setCopyParent} browse={{ kind: "folder", title: "Choose where to save the copy" }} />
            <Field id="save-as-name" label="New project name" value={copyName} onChange={setCopyName} />
            <div className="row-wrap">
              <Button type="submit" disabled={controller.busy || !copyName.trim()}>
                Save Copy
              </Button>
            </div>
          </form>
        )}

        <form
          className="stack-sm"
          onSubmit={(event) => {
            event.preventDefault();
            void controller.importMedia(importPath).then(() => setImportPath(""));
          }}
        >
          <Field id="import-media-path" label="Add an image or video to this project" value={importPath} onChange={setImportPath} placeholder="e.g., C:\Footage\clip.mp4" browse={{ kind: "file", accept: "media", title: "Choose an image or video" }} />
          <div className="row-wrap">
            <Button type="submit" disabled={controller.busy || !importPath.trim()}>
              Import Media
            </Button>
            <Button disabled={controller.busy || project.media_count === 0} onClick={() => void controller.verify()}>
              Verify Media
            </Button>
          </div>
        </form>

        {controller.media.length === 0 ? (
          <p className="field-hint">No media yet. Import an image or video from disk.</p>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <caption className="sr-only">Imported media</caption>
              <thead>
                <tr>
                  <th>Preview</th>
                  <th>Name</th>
                  <th>Kind</th>
                  <th>Size</th>
                  <th>SHA-256</th>
                </tr>
              </thead>
              <tbody>
                {controller.media.map((item) => (
                  <tr key={item.sha256}>
                    <td>
                      {controller.thumbs[item.sha256] ? (
                        <img src={controller.thumbs[item.sha256]} alt={`Thumbnail of ${item.name}`} width={48} />
                      ) : (
                        <span className="field-hint">
                          {item.thumb_status === "ready" ? "Loading…" : `No thumbnail (${item.thumb_status})`}
                        </span>
                      )}
                    </td>
                    <td>{item.name}</td>
                    <td>{item.kind}</td>
                    <td className="mono">{item.size.toLocaleString("en-US")} B</td>
                    <td className="mono">{item.sha256.slice(0, 12)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {controller.hasMoreMedia && (
              <Button disabled={controller.busy} onClick={() => void controller.loadMoreMedia()}>
                Load More Media
              </Button>
            )}
          </div>
        )}
      </div>
    </Card>
  );
}
