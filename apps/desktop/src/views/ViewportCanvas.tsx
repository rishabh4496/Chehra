import { useEffect, useRef } from "react";
import type { ThemeMode } from "../design-system/tokens";

export type RenderPassId = "rgb" | "depth" | "normals" | "motion" | "confidence" | "ab";

interface ViewportCanvasProps {
  yawDeg: number;
  pitchDeg: number;
  zoom: number;
  jawOpen: number;
  blink: number;
  pass: RenderPassId;
  splitPercent: number;
  theme: ThemeMode;
  onOrbitChange: (yaw: number, pitch: number) => void;
}

/**
 * Renders a deterministic right-handed XYZ coordinate rig and geometric calibration proxy
 * (no mock rendered face photography) with multi-pass diagnostic overlays.
 */
export function ViewportCanvas({
  yawDeg,
  pitchDeg,
  zoom,
  jawOpen,
  blink,
  pass,
  splitPercent,
  theme,
  onOrbitChange,
}: ViewportCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const dragRef = useRef<{ x: number; y: number; yaw: number; pitch: number } | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const dpr = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    const width = Math.max(320, Math.round(rect.width * dpr));
    const height = Math.max(220, Math.round(rect.height * dpr));
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }

    const styles = getComputedStyle(document.documentElement);
    const bg = styles.getPropertyValue("--bg-canvas").trim() || "#0B0E14";
    const gridColor = styles.getPropertyValue("--viewport-grid").trim() || "#243044";
    const wireColor = styles.getPropertyValue("--viewport-wire").trim() || "#38BDF8";
    const protectedColor = styles.getPropertyValue("--viewport-protected").trim() || "#2DD4BF";
    const inferredColor = styles.getPropertyValue("--viewport-inferred").trim() || "#C084FC";
    const textColor = styles.getPropertyValue("--text-primary").trim() || "#F3F6FA";
    const mutedText = styles.getPropertyValue("--text-muted").trim() || "#91A1B7";

    ctx.save();
    ctx.scale(dpr, dpr);
    const w = width / dpr;
    const h = height / dpr;

    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, w, h);

    // Reference metric floor grid
    ctx.strokeStyle = gridColor;
    ctx.lineWidth = 1;
    for (let x = 24; x < w; x += 32) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, h);
      ctx.stroke();
    }
    for (let y = 24; y < h; y += 32) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(w, y);
      ctx.stroke();
    }

    const cx = w * 0.5;
    const cy = h * 0.5;
    const yaw = (yawDeg * Math.PI) / 180;
    const pitch = (pitchDeg * Math.PI) / 180;
    const scale = 86 * zoom;

    const project = (x: number, y: number, z: number): [number, number, number] => {
      const cosY = Math.cos(yaw);
      const sinY = Math.sin(yaw);
      const x1 = x * cosY - z * sinY;
      const z1 = x * sinY + z * cosY;

      const cosP = Math.cos(pitch);
      const sinP = Math.sin(pitch);
      const y2 = y * cosP - z1 * sinP;
      const z2 = y * sinP + z1 * cosP;

      const persp = 3.2 / Math.max(1.2, 3.2 - z2 * 0.45);
      return [cx + x1 * scale * persp, cy - y2 * scale * persp, z2];
    };

    // Right-handed coordinate axes (+X red, +Y green, +Z blue) anchored cleanly at bottom-left
    const origin = project(-1.15, -0.62, 0);
    const axisSpecs: Array<{ vec: [number, number, number]; color: string; label: string }> = [
      { vec: [-0.72, -0.62, 0], color: "#EF4444", label: "+X (m)" },
      { vec: [-1.15, -0.18, 0], color: "#10B981", label: "+Y (m)" },
      { vec: [-1.15, -0.62, 0.43], color: wireColor, label: "+Z (m)" },
    ];
    ctx.font = "11px monospace";
    for (const axis of axisSpecs) {
      const tip = project(...axis.vec);
      ctx.strokeStyle = axis.color;
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(origin[0], origin[1]);
      ctx.lineTo(tip[0], tip[1]);
      ctx.stroke();
      ctx.fillStyle = textColor;
      ctx.fillText(axis.label, tip[0] + 4, tip[1] - 4);
    }

    // Geometric calibration ellipsoid (head proxy rig, distinct from real face)
    const primaryStroke =
      pass === "depth"
        ? "#60A5FA"
        : pass === "normals"
          ? "#34D399"
          : pass === "motion"
            ? "#F59E0B"
            : pass === "confidence"
              ? protectedColor
              : wireColor;

    ctx.lineWidth = 1.5;
    for (let lat = -60; lat <= 60; lat += 30) {
      const phi = (lat * Math.PI) / 180;
      const r = Math.cos(phi) * 0.72;
      const y = Math.sin(phi) * 0.92;
      ctx.beginPath();
      ctx.strokeStyle = lat < -20 ? inferredColor : primaryStroke;
      for (let lon = 0; lon <= 360; lon += 15) {
        const theta = (lon * Math.PI) / 180;
        const p = project(Math.cos(theta) * r, y, Math.sin(theta) * r * 0.88);
        if (lon === 0) ctx.moveTo(p[0], p[1]);
        else ctx.lineTo(p[0], p[1]);
      }
      ctx.stroke();
    }

    for (let lon = 0; lon < 180; lon += 30) {
      const theta = (lon * Math.PI) / 180;
      ctx.beginPath();
      ctx.strokeStyle = primaryStroke;
      for (let lat = -90; lat <= 90; lat += 10) {
        const phi = (lat * Math.PI) / 180;
        const r = Math.cos(phi) * 0.72;
        const y = Math.sin(phi) * 0.92;
        const p = project(Math.cos(theta) * r, y, Math.sin(theta) * r * 0.88);
        if (lat === -90) ctx.moveTo(p[0], p[1]);
        else ctx.lineTo(p[0], p[1]);
      }
      ctx.stroke();
    }

    // Geometric landmark rig cues (orbit + jaw calibration markers, not face art)
    const eyeScale = Math.max(0.15, 1 - blink * 0.85);
    const leftMarker = project(-0.24, 0.18, 0.62);
    const rightMarker = project(0.24, 0.18, 0.62);
    const jawMarker = project(0, -0.34 - jawOpen * 0.16, 0.58);
    ctx.strokeStyle = protectedColor;
    ctx.lineWidth = 2;
    for (const m of [leftMarker, rightMarker]) {
      ctx.beginPath();
      ctx.ellipse(m[0], m[1], 10 * zoom, 6 * zoom * eyeScale, 0, 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.beginPath();
    ctx.ellipse(jawMarker[0], jawMarker[1], 14 * zoom, (3 + jawOpen * 10) * zoom, 0, 0, Math.PI * 2);
    ctx.stroke();

    // Live A/B split curtain when in A/B pass
    if (pass === "ab") {
      const splitX = (w * splitPercent) / 100;
      ctx.fillStyle = theme === "dark" ? "rgba(45, 212, 191, 0.08)" : "rgba(15, 118, 110, 0.09)";
      ctx.fillRect(0, 0, splitX, h);
      ctx.strokeStyle = protectedColor;
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(splitX, 0);
      ctx.lineTo(splitX, h);
      ctx.stroke();
      ctx.fillStyle = textColor;
      ctx.fillText("A: Observed Frame", 12, 22);
      ctx.fillText("B: Fitted Geometry Proxy", Math.min(w - 165, splitX + 10), 22);
    } else {
      ctx.fillStyle = mutedText;
      ctx.fillText(`PASS: ${pass.toUpperCase()} · GEOMETRIC CALIBRATION RIG (NO MOCK FACE)`, 12, 22);
    }

    ctx.restore();
  }, [yawDeg, pitchDeg, zoom, jawOpen, blink, pass, splitPercent, theme]);

  return (
    <canvas
      ref={canvasRef}
      className="viewport-canvas"
      role="img"
      tabIndex={0}
      aria-label={`3D coordinate rig viewport at yaw ${yawDeg} degrees, pitch ${pitchDeg} degrees, pass ${pass}. Use arrow keys to orbit or R to reset.`}
      onKeyDown={(e) => {
        if (e.key === "ArrowLeft") {
          e.preventDefault();
          onOrbitChange(Math.max(-180, yawDeg - 10), pitchDeg);
        } else if (e.key === "ArrowRight") {
          e.preventDefault();
          onOrbitChange(Math.min(180, yawDeg + 10), pitchDeg);
        } else if (e.key === "ArrowUp") {
          e.preventDefault();
          onOrbitChange(yawDeg, Math.min(60, pitchDeg + 5));
        } else if (e.key === "ArrowDown") {
          e.preventDefault();
          onOrbitChange(yawDeg, Math.max(-60, pitchDeg - 5));
        } else if (e.key.toLowerCase() === "r") {
          e.preventDefault();
          onOrbitChange(0, 0);
        }
      }}
      onPointerDown={(e) => {
        dragRef.current = { x: e.clientX, y: e.clientY, yaw: yawDeg, pitch: pitchDeg };
      }}
      onPointerMove={(e) => {
        if (!dragRef.current) return;
        const dx = e.clientX - dragRef.current.x;
        const dy = e.clientY - dragRef.current.y;
        const nextYaw = Math.max(-180, Math.min(180, Math.round(dragRef.current.yaw + dx * 0.5)));
        const nextPitch = Math.max(-60, Math.min(60, Math.round(dragRef.current.pitch + dy * 0.4)));
        onOrbitChange(nextYaw, nextPitch);
      }}
      onPointerUp={() => {
        dragRef.current = null;
      }}
      onPointerLeave={() => {
        dragRef.current = null;
      }}
    />
  );
}
