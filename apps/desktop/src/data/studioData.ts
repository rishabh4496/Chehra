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

export const RECENT_PROJECTS: readonly ProjectSummary[] = [
  {
    id: "proj-stage06-preview",
    name: "Studio Rig Calibration (Design Preview)",
    updatedAt: "2026-12-15 16:00",
    identities: 2,
    targetFps: 24,
    path: "projects/studio-rig-calibration.chehra",
  },
  {
    id: "proj-archive-clip",
    name: "Dual-Person Occlusion Fixture",
    updatedAt: "2026-12-14 19:40",
    identities: 1,
    targetFps: 24,
    path: "projects/dual-person-occlusion.chehra",
  },
];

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

export const MODEL_REGISTRY_SUMMARY: readonly ModelRegistryEntry[] = [
  {
    id: "mediapipe-face-landmarker",
    name: "MediaPipe Face Landmarker",
    version: "float16/1",
    license: "Apache-2.0",
    sha256Prefix: "64184e229b26",
    sizeLabel: "3,758,596 B",
    status: "approved",
    reason: "Approved in Stage 02/03; requires signed manifest verification on install.",
  },
  {
    id: "mediapipe-hand-landmarker",
    name: "MediaPipe Hand Landmarker",
    version: "float16/1",
    license: "Apache-2.0",
    sha256Prefix: "fbc2a30080c3",
    sizeLabel: "7,819,105 B",
    status: "approved",
    reason: "Approved in Stage 02/03 for hand-occlusion tracking.",
  },
  {
    id: "flame-2023-open",
    name: "FLAME 2023 Open (flame2023_Open.pkl)",
    version: "unverified",
    license: "CC-BY-4.0 + restrictions",
    sha256Prefix: "unverified",
    sizeLabel: "Pending account download",
    status: "quarantined",
    reason: "Quarantined pending legal review of provider use restrictions (Stage 02).",
  },
  {
    id: "sam2.1-hiera-small",
    name: "SAM 2.1 Hiera Small",
    version: "092824",
    license: "Apache-2.0 (SA-1B unresolved)",
    sha256Prefix: "6d1aa6f30de5",
    sizeLabel: "184,416,285 B",
    status: "quarantined",
    reason: "Quarantined: SA-1B training data commercial clearance unresolved.",
  },
  {
    id: "depth-anything-v2-small",
    name: "Depth Anything V2 Small",
    version: "5426e4f0",
    license: "Apache-2.0 (teacher unresolved)",
    sha256Prefix: "3152477ce0d8",
    sizeLabel: "99,173,660 B",
    status: "quarantined",
    reason: "Quarantined pending legal review of synthetic teacher dataset terms.",
  },
  {
    id: "raft-small-c-t-v2",
    name: "Torchvision RAFT small C_T_V2",
    version: "excluded",
    license: "Research-only training data",
    sha256Prefix: "blocked",
    sizeLabel: "4,006,189 B",
    status: "rejected",
    reason: "Rejected in Stage 02 procurement audit; excluded from distribution.",
  },
];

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
