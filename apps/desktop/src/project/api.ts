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

function hasTauri(): boolean {
  return Boolean((window as unknown as { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__);
}

function httpBridgeToken(): string | undefined {
  return (window as unknown as { __CHEHRA_BRIDGE_TOKEN__?: string }).__CHEHRA_BRIDGE_TOKEN__;
}

/** True inside the Tauri shell OR the local Pinokio loopback HTTP bridge; plain browser preview has no storage. */
export function desktopAvailable(): boolean {
  return hasTauri() || Boolean(httpBridgeToken());
}

export async function checkProtocolVersion(): Promise<number> {
  if (hasTauri()) {
    return await invoke<number>("check_protocol");
  }
  const token = httpBridgeToken();
  if (!token) throw new ProjectCallError("worker_unavailable", "No local runtime.");
  const resp = await fetch("/api/rpc", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Chehra-Bridge-Token": token },
    body: JSON.stringify({ cmd: "check_protocol" }),
  });
  const data = (await resp.json()) as { version: number };
  return data.version;
}

export async function projectCall<T>(op: string, args: Record<string, unknown> = {}): Promise<T> {
  let reply: Reply<T>;
  try {
    if (hasTauri()) {
      reply = await invoke<Reply<T>>("project_request", { op, args });
    } else {
      const token = httpBridgeToken();
      if (!token) throw new Error("Desktop runtime unavailable");
      const resp = await fetch("/api/rpc", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Chehra-Bridge-Token": token },
        body: JSON.stringify({ cmd: "project_request", op, args }),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      reply = (await resp.json()) as Reply<T>;
    }
  } catch (error) {
    throw new ProjectCallError("worker_unavailable", String(error));
  }
  if (!reply.ok) throw new ProjectCallError(reply.code, reply.message);
  return reply.result;
}
