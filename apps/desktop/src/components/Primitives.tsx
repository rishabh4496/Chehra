import { useEffect, useId, useRef } from "react";
import { IconClose } from "./Icons";

export type ButtonVariant = "default" | "primary" | "secondary" | "ghost" | "danger";

export interface ButtonProps extends React.ComponentPropsWithRef<"button"> {
  variant?: ButtonVariant;
  size?: "sm" | "md";
  active?: boolean;
}

export function Button({
  variant = "default",
  size = "md",
  active = false,
  className = "",
  type = "button",
  ...rest
}: ButtonProps) {
  const variantClass = variant === "default" ? "" : `btn-${variant}`;
  const sizeClass = size === "sm" ? "btn-sm" : "";
  const activeClass = active ? "btn-active" : "";
  return (
    <button
      type={type}
      className={`btn ${variantClass} ${sizeClass} ${activeClass} ${className}`.trim()}
      {...rest}
    />
  );
}

export type BadgeTone = "neutral" | "success" | "warning" | "danger" | "synthetic" | "info";

export function Badge({
  tone = "neutral",
  children,
}: {
  tone?: BadgeTone;
  children: React.ReactNode;
}) {
  const toneClass = tone === "neutral" ? "" : `badge-${tone}`;
  return <span className={`badge ${toneClass}`.trim()}>{children}</span>;
}

export function Card({
  title,
  description,
  actions,
  elevated = false,
  children,
}: {
  title?: string;
  description?: string;
  actions?: React.ReactNode;
  elevated?: boolean;
  children: React.ReactNode;
}) {
  return (
    <section className={`card ${elevated ? "card-elevated" : ""}`.trim()}>
      {(title || description || actions) && (
        <header className="card-header">
          <div>
            {title && <h2 className="card-title">{title}</h2>}
            {description && <p className="card-desc">{description}</p>}
          </div>
          {actions && <div className="row-wrap">{actions}</div>}
        </header>
      )}
      {children}
    </section>
  );
}

export function SwitchRow({
  label,
  hint,
  checked,
  disabled = false,
  disabledReason,
  onToggle,
}: {
  label: string;
  hint?: string;
  checked: boolean;
  disabled?: boolean;
  disabledReason?: string;
  onToggle: (next: boolean) => void;
}) {
  const labelId = useId();
  const hintId = useId();
  return (
    <div className="switch-row">
      <div>
        <div id={labelId} className="field-label">
          {label}
        </div>
        {hint && (
          <div id={hintId} className="field-hint">
            {hint}
          </div>
        )}
        {disabled && disabledReason && (
          <div className="disabled-note">Locked: {disabledReason}</div>
        )}
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-labelledby={labelId}
        aria-describedby={hint ? hintId : undefined}
        disabled={disabled}
        className="switch-btn"
        onClick={() => onToggle(!checked)}
      >
        <span className="switch-thumb" aria-hidden="true" />
      </button>
    </div>
  );
}

export function ProgressBar({ value, label }: { value: number; label: string }) {
  const clamped = Math.max(0, Math.min(100, value));
  return (
    <div className="stack-sm">
      <div className="row-wrap" style={{ justifyContent: "space-between" }}>
        <span className="field-label">{label}</span>
        <span className="field-hint mono">{clamped}%</span>
      </div>
      <div
        className="progress-track"
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={clamped}
      >
        <div className="progress-fill" style={{ width: `${clamped}%` }} />
      </div>
    </div>
  );
}

export function EmptyState({
  title,
  body,
  action,
}: {
  title: string;
  body: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="state-panel" role="region" aria-label={title}>
      <h2 className="card-title">{title}</h2>
      <p className="card-desc">{body}</p>
      {action && <div className="row-wrap">{action}</div>}
    </div>
  );
}

export function LoadingState({
  title,
  detail,
  onCancel,
}: {
  title: string;
  detail: string;
  onCancel?: () => void;
}) {
  return (
    <div className="state-panel" aria-busy="true" aria-live="polite">
      <h2 className="card-title">{title}</h2>
      <p className="card-desc">{detail}</p>
      <div className="skeleton-bar" style={{ width: "68%" }} />
      <div className="skeleton-bar" style={{ width: "45%" }} />
      {onCancel && (
        <Button size="sm" onClick={onCancel}>
          Cancel and return to view
        </Button>
      )}
    </div>
  );
}

export function ErrorState({
  title,
  detail,
  onRetry,
  onDismiss,
}: {
  title: string;
  detail: string;
  onRetry?: () => void;
  onDismiss?: () => void;
}) {
  return (
    <div className="alert alert-danger" role="alert">
      <div className="stack-sm">
        <strong>{title}</strong>
        <span>{detail}</span>
      </div>
      <div className="row-wrap">
        {onRetry && (
          <Button size="sm" variant="danger" onClick={onRetry}>
            Retry
          </Button>
        )}
        {onDismiss && (
          <Button size="sm" onClick={onDismiss}>
            Recover normal state
          </Button>
        )}
      </div>
    </div>
  );
}

export function DisabledControl({
  label,
  reason,
}: {
  label: string;
  reason: string;
}) {
  const reasonId = useId();
  return (
    <div className="stack-sm">
      <Button disabled aria-describedby={reasonId}>
        {label}
      </Button>
      <p id={reasonId} className="disabled-note">
        Disabled: {reason}
      </p>
    </div>
  );
}

export function ModalDialog({
  open,
  title,
  onClose,
  initialFocusRef,
  children,
}: {
  open: boolean;
  title: string;
  onClose: () => void;
  initialFocusRef?: React.RefObject<HTMLElement | null>;
  children: React.ReactNode;
}) {
  const titleId = useId();
  const panelRef = useRef<HTMLDivElement>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!open) return;
    previousFocusRef.current = document.activeElement as HTMLElement | null;
    const target = initialFocusRef?.current ?? panelRef.current;
    target?.focus();

    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
        return;
      }
      if (event.key !== "Tab" || !panelRef.current) return;
      const focusable = panelRef.current.querySelectorAll<HTMLElement>(
        'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
      );
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }

    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      previousFocusRef.current?.focus();
    };
  }, [open, onClose, initialFocusRef]);

  if (!open) return null;

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={panelRef}
        className="modal-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
      >
        <div className="card-header">
          <h2 id={titleId} className="card-title">
            {title}
          </h2>
          <Button variant="ghost" size="sm" aria-label={`Close ${title}`} onClick={onClose}>
            <IconClose />
          </Button>
        </div>
        {children}
      </div>
    </div>
  );
}
