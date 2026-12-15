import { useCallback, useEffect, useRef, useState } from "react";
import {
  desktopAvailable,
  projectCall,
  ProjectCallError,
  type MediaItem,
  type MediaPage,
  type OpenResult,
  type Preferences,
  type ProjectStatus,
  type RecentItem,
  type StartupInfo,
} from "./api";

export interface ProjectController {
  available: boolean;
  ready: boolean;
  busy: boolean;
  error: string | null;
  notice: string | null;
  project: ProjectStatus | null;
  updateProjectStatus: (status: ProjectStatus) => void;
  media: MediaItem[];
  hasMoreMedia: boolean;
  loadMoreMedia: () => Promise<void>;
  thumbs: Record<string, string>;
  recent: RecentItem[];
  reopenLast: boolean;
  defaultParent: string;
  recovery: { path: string; name: string }[];
  unsavedPrompt: boolean;
  create: (parent: string, name: string) => Promise<void>;
  open: (path: string, recovery?: "recover" | "discard") => Promise<void>;
  discardRecovery: (path: string) => Promise<void>;
  dismissRecovery: () => void;
  save: () => Promise<void>;
  saveAs: (parent: string, name: string) => Promise<void>;
  requestClose: () => Promise<void>;
  cancelClose: () => void;
  closeProject: (discard: boolean) => Promise<void>;
  importMedia: (path: string) => Promise<void>;
  verify: () => Promise<void>;
  removeRecent: (path: string) => Promise<void>;
  setReopenLast: (next: boolean) => Promise<void>;
}

interface Options {
  theme: Preferences["theme"];
  density: Preferences["density"];
  reducedMotion: boolean;
  onPreferences: (prefs: Preferences) => void;
  onAnnounce: (message: string) => void;
}

export function useProjectController(options: Options): ProjectController {
  const { onPreferences, onAnnounce } = options;
  const available = desktopAvailable();
  const [ready, setReady] = useState(!available);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [project, setProject] = useState<ProjectStatus | null>(null);
  const [media, setMedia] = useState<MediaItem[]>([]);
  const [mediaCursor, setMediaCursor] = useState<number | null>(null);
  const [thumbs, setThumbs] = useState<Record<string, string>>({});
  const [recent, setRecent] = useState<RecentItem[]>([]);
  const [reopenLast, setReopenLastState] = useState(false);
  const [defaultParent, setDefaultParent] = useState("");
  const [recovery, setRecovery] = useState<{ path: string; name: string }[]>([]);
  const [unsavedPrompt, setUnsavedPrompt] = useState(false);
  const loaded = useRef(false);

  const run = useCallback(
    async (work: () => Promise<void>) => {
      setBusy(true);
      setError(null);
      try {
        await work();
      } catch (caught) {
        setError(caught instanceof ProjectCallError ? caught.message : String(caught));
      } finally {
        setBusy(false);
      }
    },
    []
  );

  const refreshRecent = useCallback(async () => {
    const info = await projectCall<StartupInfo>("startup");
    setRecent(info.recent);
    setRecovery(info.recovery);
  }, []);

  const adopt = useCallback(
    async (result: OpenResult) => {
      setProject(result.project);
      setMedia(result.media);
      setMediaCursor(result.next_cursor);
      setThumbs({});
      setUnsavedPrompt(false);
      onAnnounce(`Opened project ${result.project.name}`);
      await refreshRecent();
    },
    [onAnnounce, refreshRecent]
  );

  const open = useCallback(
    (path: string, mode?: "recover" | "discard") =>
      run(async () => {
        try {
          await adopt(await projectCall<OpenResult>("project.open", { path, recovery: mode ?? null }));
        } catch (caught) {
          if (caught instanceof ProjectCallError && caught.code === "recovery_required") {
            setRecovery((list) =>
              list.some((item) => item.path === path) ? list : [...list, { path, name: path }]
            );
            setError("This project has unsaved work from an earlier session. Choose Recover or Discard.");
            return;
          }
          throw caught;
        }
      }),
    [run, adopt]
  );

  // Startup only reports. It opens a project solely when the user previously opted in.
  useEffect(() => {
    if (!available || loaded.current) return;
    loaded.current = true;
    void (async () => {
      try {
        const info = await projectCall<StartupInfo>("startup");
        onPreferences(info.preferences);
        setReopenLastState(info.preferences.reopen_last);
        setRecent(info.recent);
        setRecovery(info.recovery);
        setDefaultParent(info.default_parent);
        if (info.warnings.length) setNotice(info.warnings.join(" "));
        if (info.auto_open) await open(info.auto_open);
      } catch (caught) {
        setError(caught instanceof ProjectCallError ? caught.message : String(caught));
      } finally {
        setReady(true);
      }
    })();
  }, [available, onPreferences, open]);

  // Persist appearance preferences once the stored ones have been applied.
  useEffect(() => {
    if (!available || !ready) return;
    void projectCall("prefs.set", {
      theme: options.theme,
      density: options.density,
      reduced_motion: options.reducedMotion,
    }).catch(() => undefined);
  }, [available, ready, options.theme, options.density, options.reducedMotion]);

  // Thumbnails are fetched lazily, one reply per image, each within the IPC frame limit.
  useEffect(() => {
    for (const item of media) {
      if (item.thumb_status === "ready" && !thumbs[item.sha256]) {
        void projectCall<{ data_url: string }>("project.thumbnail", { sha256: item.sha256 })
          .then((reply) => setThumbs((current) => ({ ...current, [item.sha256]: reply.data_url })))
          .catch(() => undefined);
      }
    }
  }, [media, thumbs]);

  return {
    available,
    ready,
    busy,
    error,
    notice,
    project,
    updateProjectStatus: (status) => {
      setProject(status);
      if (status.media_count !== project?.media_count) {
        void projectCall<MediaPage>("project.media").then((page) => {
          setMedia(page.media);
          setMediaCursor(page.next_cursor);
        }, (failure: unknown) => setError(String(failure)));
      }
    },
    media,
    hasMoreMedia: mediaCursor !== null,
    loadMoreMedia: () =>
      run(async () => {
        if (mediaCursor === null) return;
        const page = await projectCall<MediaPage>("project.media", { after: mediaCursor });
        setMedia((current) => [...current, ...page.media]);
        setMediaCursor(page.next_cursor);
      }),
    thumbs,
    recent,
    reopenLast,
    defaultParent,
    recovery,
    unsavedPrompt,
    open,
    create: (parent, name) =>
      run(async () => adopt(await projectCall<OpenResult>("project.create", { parent, name }))),
    discardRecovery: (path) =>
      run(async () => {
        await projectCall("project.discard_recovery", { path });
        setNotice("Discarded the unsaved work; the project is back at its last saved state.");
        await refreshRecent();
      }),
    dismissRecovery: () => setRecovery([]),
    save: () =>
      run(async () => {
        const reply = await projectCall<{ project: ProjectStatus }>("project.save");
        setProject(reply.project);
        onAnnounce("Project saved.");
      }),
    saveAs: (parent, name) =>
      run(async () => {
        const reply = await projectCall<OpenResult>("project.save_as", { parent, name });
        setProject(reply.project);
        setMedia(reply.media);
        setMediaCursor(reply.next_cursor);
        setThumbs({});
        onAnnounce(`Saved a copy as ${reply.project.name}.`);
        await refreshRecent();
      }),
    requestClose: () =>
      run(async () => {
        if (project?.dirty) {
          setUnsavedPrompt(true);
          return;
        }
        await projectCall("project.close", { discard: false });
        setProject(null);
        setMedia([]);
        setMediaCursor(null);
        setThumbs({});
        onAnnounce("Project closed.");
        await refreshRecent();
      }),
    cancelClose: () => setUnsavedPrompt(false),
    closeProject: (discard) =>
      run(async () => {
        if (!discard) await projectCall("project.save");
        await projectCall("project.close", { discard });
        setProject(null);
        setMedia([]);
        setMediaCursor(null);
        setThumbs({});
        setUnsavedPrompt(false);
        onAnnounce(discard ? "Closed and discarded unsaved changes." : "Saved and closed.");
        await refreshRecent();
      }),
    importMedia: (path) =>
      run(async () => {
        const reply = await projectCall<MediaPage & {
          import: { duplicate: boolean } & ProjectStatus;
        }>("project.import", { path });
        setMedia(reply.media);
        setMediaCursor(reply.next_cursor);
        const { duplicate, ...status } = reply.import;
        setProject(status);
        setNotice(duplicate ? "That file is already in the project." : "Media imported.");
      }),
    verify: () =>
      run(async () => {
        const reply = await projectCall<{ checked: number; damaged: string[]; damaged_count?: number }>("project.verify");
        const damaged = reply.damaged_count ?? reply.damaged.length;
        setNotice(
          damaged
            ? `${damaged} of ${reply.checked} media files failed their checksum.`
            : `All ${reply.checked} media files match their checksums.`
        );
      }),
    removeRecent: (path) =>
      run(async () => {
        await projectCall("recent.remove", { path });
        await refreshRecent();
      }),
    setReopenLast: (next) =>
      run(async () => {
        await projectCall("prefs.set", { reopen_last: next });
        setReopenLastState(next);
      }),
  };
}
