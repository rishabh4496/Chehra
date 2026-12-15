import type { WorkspaceViewId } from "../design-system/tokens";

interface IconProps {
  size?: number;
  label?: string;
}

function SvgBase({ size = 16, label, children }: IconProps & { children: React.ReactNode }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden={label ? undefined : true}
      role={label ? "img" : undefined}
      aria-label={label}
    >
      {children}
    </svg>
  );
}

export function IconBrand(props: IconProps) {
  return (
    <SvgBase {...props}>
      <circle cx="12" cy="12" r="9" />
      <ellipse cx="12" cy="12" rx="4.5" ry="9" />
      <line x1="3" y1="12" x2="21" y2="12" />
    </SvgBase>
  );
}

export function IconSearch(props: IconProps) {
  return (
    <SvgBase {...props}>
      <circle cx="11" cy="11" r="7" />
      <line x1="20" y1="20" x2="16" y2="16" />
    </SvgBase>
  );
}

export function IconTheme(props: IconProps) {
  return (
    <SvgBase {...props}>
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32l1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32l1.41-1.41" />
    </SvgBase>
  );
}

export function IconHelp(props: IconProps) {
  return (
    <SvgBase {...props}>
      <circle cx="12" cy="12" r="9" />
      <path d="M9.5 9a2.5 2.5 0 0 1 5 0c0 1.5-2.5 2-2.5 3.5" />
      <circle cx="12" cy="17" r="0.5" fill="currentColor" />
    </SvgBase>
  );
}

export function IconSidebar(props: IconProps) {
  return (
    <SvgBase {...props}>
      <rect x="3" y="4" width="18" height="16" rx="2" />
      <line x1="9" y1="4" x2="9" y2="20" />
    </SvgBase>
  );
}

export function IconInspector(props: IconProps) {
  return (
    <SvgBase {...props}>
      <rect x="3" y="4" width="18" height="16" rx="2" />
      <line x1="15" y1="4" x2="15" y2="20" />
    </SvgBase>
  );
}

export function IconClose(props: IconProps) {
  return (
    <SvgBase {...props}>
      <line x1="18" y1="6" x2="6" y2="18" />
      <line x1="6" y1="6" x2="18" y2="18" />
    </SvgBase>
  );
}

export function IconShield(props: IconProps) {
  return (
    <SvgBase {...props}>
      <path d="M12 3l7 3v5c0 5-3.5 8.5-7 10-3.5-1.5-7-5-7-10V6l7-3z" />
      <polyline points="9 12 11 14 15 10" />
    </SvgBase>
  );
}

export function IconCheck(props: IconProps) {
  return (
    <SvgBase {...props}>
      <path d="M5 12.5l4.5 4.5L19 7.5" />
    </SvgBase>
  );
}

export function ViewIcon({ id, size = 16 }: { id: WorkspaceViewId; size?: number }) {
  switch (id) {
    case "studio":
      return (
        <SvgBase size={size}>
          <circle cx="6" cy="6" r="2.5" />
          <circle cx="6" cy="18" r="2.5" />
          <path d="M6 8.5v7" />
          <path d="M11 6h10M11 18h10M11 12h7" />
        </SvgBase>
      );
    case "dashboard":
      return (
        <SvgBase size={size}>
          <rect x="3" y="3" width="7" height="7" rx="1" />
          <rect x="14" y="3" width="7" height="7" rx="1" />
          <rect x="3" y="14" width="7" height="7" rx="1" />
          <rect x="14" y="14" width="7" height="7" rx="1" />
        </SvgBase>
      );
    case "identities":
      return (
        <SvgBase size={size}>
          <circle cx="12" cy="8" r="4" />
          <path d="M5 20a7 7 0 0 1 14 0" />
        </SvgBase>
      );
    case "faceset":
      return (
        <SvgBase size={size}>
          <circle cx="12" cy="12" r="9" />
          <ellipse cx="12" cy="12" rx="4" ry="9" />
          <path d="M3.5 9h17M3.5 15h17" />
        </SvgBase>
      );
    case "viewport":
      return (
        <SvgBase size={size}>
          <path d="M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3z" />
          <path d="M12 12l8-4.5M12 12v9M12 12L4 7.5" />
        </SvgBase>
      );
    case "timeline":
      return (
        <SvgBase size={size}>
          <line x1="3" y1="6" x2="21" y2="6" />
          <line x1="3" y1="12" x2="21" y2="12" />
          <line x1="3" y1="18" x2="21" y2="18" />
          <line x1="10" y1="3" x2="10" y2="21" />
        </SvgBase>
      );
    case "masks":
      return (
        <SvgBase size={size}>
          <rect x="4" y="4" width="16" height="16" rx="2" />
          <circle cx="12" cy="12" r="4" />
        </SvgBase>
      );
    case "models":
      return (
        <SvgBase size={size}>
          <ellipse cx="12" cy="6" rx="8" ry="3" />
          <path d="M4 6v6c0 1.66 3.58 3 8 3s8-1.34 8-3V6" />
          <path d="M4 12v6c0 1.66 3.58 3 8 3s8-1.34 8-3v-6" />
        </SvgBase>
      );
    case "jobs":
      return (
        <SvgBase size={size}>
          <polyline points="4 17 10 11 13 14 20 7" />
          <polyline points="15 7 20 7 20 12" />
        </SvgBase>
      );
    case "diagnostics":
      return (
        <SvgBase size={size}>
          <path d="M3 12h4l3-7 4 14 3-7h4" />
        </SvgBase>
      );
    case "export":
      return (
        <SvgBase size={size}>
          <path d="M12 3v12m0-12l-4 4m4-4l4 4" />
          <path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2" />
        </SvgBase>
      );
    case "settings":
      return (
        <SvgBase size={size}>
          <circle cx="12" cy="12" r="3" />
          <path d="M12 2v3m0 14v3M4.2 7.5l2.6 1.5m10.4 6l2.6 1.5M4.2 16.5l2.6-1.5m10.4-6l2.6-1.5" />
        </SvgBase>
      );
    case "catalog":
      return (
        <SvgBase size={size}>
          <rect x="3" y="4" width="8" height="7" rx="1" />
          <rect x="13" y="4" width="8" height="7" rx="1" />
          <rect x="3" y="13" width="18" height="7" rx="1" />
        </SvgBase>
      );
  }
}
