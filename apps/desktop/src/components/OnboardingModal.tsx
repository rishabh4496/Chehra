import { useRef } from "react";
import { KEYBOARD_SHORTCUTS, type WorkspaceViewId } from "../design-system/tokens";
import { Badge, Button, ModalDialog } from "./Primitives";

export function OnboardingModal({
  open,
  onClose,
  onNavigate,
  onLoadPreview,
}: {
  open: boolean;
  onClose: () => void;
  onNavigate: (view: WorkspaceViewId) => void;
  onLoadPreview: () => void;
}) {
  const startRef = useRef<HTMLButtonElement>(null);

  return (
    <ModalDialog
      open={open}
      title="Welcome to Chehra Workstation"
      onClose={onClose}
      initialFocusRef={startRef}
    >
      <p className="card-desc">
        Chehra is a local-first, consent-gated 3D facial performance studio. Fresh launches
        always start empty and never silently reopen prior projects or send data over the
        network.
      </p>

      <div className="stack-sm">
        <div className="alert">
          <div className="stack-sm">
            <strong>1. Explicit project lifecycle &amp; consent</strong>
            <span>Create a new project or explicitly pick a recent session on the dashboard.</span>
          </div>
          <Badge tone="success">Local Only</Badge>
        </div>

        <div className="alert">
          <div className="stack-sm">
            <strong>2. Verified model allowlist</strong>
            <span>
              Only signed, license-cleared artifacts in <span className="mono">registry/models.json</span>{" "}
              can be enabled. Quarantined models remain locked.
            </span>
          </div>
          <Badge tone="warning">Signed</Badge>
        </div>

        <div className="alert">
          <div className="stack-sm">
            <strong>3. Original vs. synthetic provenance</strong>
            <span>
              Genuine camera observations (teal) stay visually distinct from inferred or
              synthetic views (violet) across Faceset Studio and 3D Viewport.
            </span>
          </div>
          <Badge tone="synthetic">Tracked</Badge>
        </div>
      </div>

      <div className="row-wrap" style={{ justifyContent: "space-between" }}>
        <div className="row-wrap">
          <Button
            ref={startRef}
            variant="primary"
            onClick={() => {
              onLoadPreview();
              onClose();
            }}
          >
            Load Design Preview Workspace
          </Button>
          <Button
            onClick={() => {
              onNavigate("catalog");
              onClose();
            }}
          >
            Open Component Catalog
          </Button>
        </div>
        <Button variant="ghost" onClick={onClose}>
          Continue Empty
        </Button>
      </div>
    </ModalDialog>
  );
}

export function ShortcutsModal({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const closeBtnRef = useRef<HTMLButtonElement>(null);

  return (
    <ModalDialog
      open={open}
      title="Keyboard Shortcuts"
      onClose={onClose}
      initialFocusRef={closeBtnRef}
    >
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>Shortcut</th>
              <th>Action</th>
              <th>Scope</th>
            </tr>
          </thead>
          <tbody>
            {KEYBOARD_SHORTCUTS.map((item) => (
              <tr key={item.keys}>
                <td>
                  <kbd className="kbd">{item.keys}</kbd>
                </td>
                <td>{item.action}</td>
                <td className="field-hint">{item.scope}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="row-wrap" style={{ justifyContent: "flex-end" }}>
        <Button ref={closeBtnRef} variant="primary" onClick={onClose}>
          Close Shortcuts
        </Button>
      </div>
    </ModalDialog>
  );
}
