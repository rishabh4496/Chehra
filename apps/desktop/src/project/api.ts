import { invoke } from "@tauri-apps/api/core";

export interface ProjectStatus {
  project_id: string;
  name: string;
  path: string;
  dirty: boolean;
  revision: number;
  media_count: number;
}

export interface MediaItem {
  id: number;
  sha256: string;
  name: string;
  kind: "image" | "video";
  size: number;
  imported_at: string;
  thumb_status: "none" | "ready" | "unsupported" | "failed";
}

export interface RecentItem {
  path: string;
  name: string;
  last_opened: string;
  exists: boolean;
}

export interface Preferences {
  version: number;
  reopen_last: boolean;
  theme: "dark" | "light";
  density: "studio" | "compact";
  reduced_motion: boolean;
}

export interface StartupInfo {
  preferences: Preferences;
  recent: RecentItem[];
  recovery: { path: string; name: string }[];
  auto_open: string | null;
  warnings: string[];
  default_parent: string;
}

export interface MediaPage {
  media: MediaItem[];
  next_cursor: number | null;
}

export interface OpenResult extends MediaPage {
  project: ProjectStatus;
}

export class ProjectCallError extends Error {
  constructor(
    readonly code: string,
    message: string
  ) {
    super(message);
  }
}

type Reply<T> = { ok: true; result: T } | { ok: false; code: string; message: string };

/** True only inside the Tauri shell; the browser preview has no project storage. */
export function desktopAvailable(): boolean {
  return Boolean((window as unknown as { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__);
}

export async function projectCall<T>(op: string, args: Record<string, unknown> = {}): Promise<T> {
  let reply: Reply<T>;
  try {
    reply = await invoke<Reply<T>>("project_request", { op, args });
  } catch (error) {
    throw new ProjectCallError("worker_unavailable", String(error));
  }
  if (!reply.ok) throw new ProjectCallError(reply.code, reply.message);
  return reply.result;
}
