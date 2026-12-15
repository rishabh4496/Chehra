import registryJson from "../../../../registry/models.json";

export interface ProjectSummary {
  id: string;
  name: string;
  updatedAt: string;
  identities: number;
  targetFps: number;
  path: string;
}

export interface IdentityRecord {
  id: string;
  label: string;
  sourceKind: "original" | "synthetic" | "mixed";
  consentStatus: "verified" | "pending_review";
  occupiedBins: number;
  targetBins: number;
  confidence: string;
  updatedAt: string;
}

export interface PoseBinRecord {
  id: string;
  yawDeg: number;
  pitchDeg: number;
  origin: "empty" | "original" | "synthetic";
  candidateStatus: "approved" | "pending" | "rejected" | "none";
  confidence: number | null;
}

export interface ModelRegistryEntry {
  id: string;
  name: string;
  version: string;
  license: string;
  sha256Prefix: string;
  sizeLabel: string;
  status: "approved" | "quarantined" | "rejected";
  reason: string;
}

export interface JobEntry {
  id: string;
  stage: string;
  device: "CUDA:0" | "CPU Fallback";
  vramMb: number;
  progress: number;
  status: "running" | "queued" | "completed" | "cancelled";
  note: string;
}

// Sample data below exists only for the explicit "design preview" session. It is never shown otherwise.
export const PREVIEW_PROJECT: ProjectSummary = {
  id: "proj-design-preview",
  name: "Design Preview Session (sample data)",
  updatedAt: "not saved",
  identities: 3,
  targetFps: 24,
  path: "in-memory sample, nothing written to disk",
};

export const PREVIEW_IDENTITIES: readonly IdentityRecord[] = [
  {
    id: "id-subject-alpha",
    label: "Authorized Rig Alpha (5-View Calibration)",
    sourceKind: "original",
    consentStatus: "verified",
    occupiedBins: 5,
    targetBins: 39,
    confidence: "0.94",
    updatedAt: "Stage 06 Preview",
  },
  {
    id: "id-subject-beta",
    label: "Pilot Grid Beta (39-Bin Expansion)",
    sourceKind: "synthetic",
    consentStatus: "verified",
    occupiedBins: 24,
    targetBins: 39,
    confidence: "0.86",
    updatedAt: "Stage 06 Preview",
  },
  {
    id: "id-subject-gamma",
    label: "Multi-Angle Review Gamma",
    sourceKind: "mixed",
    consentStatus: "pending_review",
    occupiedBins: 11,
    targetBins: 39,
    confidence: "0.71",
    updatedAt: "Needs Review",
  },
];

// 39-bin pilot grid: yaw -90..+90 in 15 deg steps (13) x pitch -30/0/+30 (3)
export function buildPilotPoseBins(): PoseBinRecord[] {
  const pitches = [-30, 0, 30];
  const bins: PoseBinRecord[] = [];
  const defaultOriginals = new Set([-90, -45, 0, 45, 90]);
  const syntheticSample = new Set([-60, -30, -15, 15, 30, 60]);

  for (const pitch of pitches) {
    for (let yaw = -90; yaw <= 90; yaw += 15) {
      let origin: PoseBinRecord["origin"] = "empty";
      let candidateStatus: PoseBinRecord["candidateStatus"] = "none";
      let confidence: number | null = null;

      if (pitch === 0 && defaultOriginals.has(yaw)) {
        origin = "original";
        candidateStatus = "approved";
        confidence = 0.96;
      } else if (pitch === 0 && syntheticSample.has(yaw)) {
        origin = "synthetic";
        candidateStatus = yaw === 60 || yaw === -60 ? "pending" : "approved";
        confidence = yaw === 60 ? 0.78 : 0.89;
      }

      bins.push({
        id: `p${pitch}_y${yaw}`,
        yawDeg: yaw,
        pitchDeg: pitch,
        origin,
        candidateStatus,
        confidence,
      });
    }
  }
  return bins;
}

interface RegistryArtifact {
  id: string;
  name: string;
  status: ModelRegistryEntry["status"];
  reason: string;
  revision?: string | null;
  sha256?: string | null;
  size?: number | null;
  license?: { spdx?: string | null } | null;
}

export const MODEL_REGISTRY_SUMMARY: readonly ModelRegistryEntry[] = (
  registryJson.artifacts as RegistryArtifact[]
).map((a) => ({
  id: a.id,
  name: a.name,
  version: a.revision ?? "unrecorded",
  license: a.license?.spdx ?? "No permissive license recorded",
  sha256Prefix: a.sha256 ? a.sha256.slice(0, 12) : "none recorded",
  sizeLabel: a.size ? `${a.size.toLocaleString("en-US")} B` : "unknown",
  status: a.status,
  reason: a.reason,
}));

export const REGISTRY_COUNTS = {
  approved: MODEL_REGISTRY_SUMMARY.filter((m) => m.status === "approved").length,
  quarantined: MODEL_REGISTRY_SUMMARY.filter((m) => m.status === "quarantined").length,
  rejected: MODEL_REGISTRY_SUMMARY.filter((m) => m.status === "rejected").length,
} as const;

export const INITIAL_JOBS: readonly JobEntry[] = [
  {
    id: "job-104",
    stage: "Analysis / Landmark Calibration",
    device: "CUDA:0",
    vramMb: 1280,
    progress: 64,
    status: "running",
    note: "Within 10,240 MiB VRAM admission cap (2,042 MiB reserve).",
  },
  {
    id: "job-105",
    stage: "Pose-Bin Coverage Check",
    device: "CPU Fallback",
    vramMb: 0,
    progress: 0,
    status: "queued",
    note: "Queued behind active CUDA stage; explicit CPU fallback ready.",
  },
  {
    id: "job-103",
    stage: "Manifest Signature Verification",
    device: "CPU Fallback",
    vramMb: 0,
    progress: 100,
    status: "completed",
    note: "Exit 0 · Ed25519 trust policy checked.",
  },
];

export const STAGE05_HARDWARE_REF = {
  host: "Windows 11 x64",
  cpu: "Intel Core i9-14900K (32 logical CPUs)",
  ramBytes: "34,028,146,688 bytes",
  diskFreeBytes: "145,999,622,144 bytes",
  gpu: "NVIDIA GeForce RTX 4070 (Driver 621.40)",
  vramTotalMiB: 12282,
  cudaCheck: "CUDA ordinal 0 · 16-byte fill/readback verified (Stage 05)",
  ffmpegNote: "Software H.264 smoke passed; local GPL build excluded from distribution.",
} as const;
