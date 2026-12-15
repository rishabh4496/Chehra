import { useEffect, useRef, useState } from "react";
import type { ThemeMode } from "../design-system/tokens";

export type RenderPassId = "rgb" | "depth" | "normals" | "motion" | "confidence" | "ab";

export interface ViewportMetrics {
  backend: "webgl2" | "canvas2d";
  frameMs: number;
  fps: number;
}

interface ViewportCanvasProps {
  yawDeg: number;
  pitchDeg: number;
  zoom: number;
  jawOpen: number;
  blink: number;
  pass: RenderPassId;
  splitPercent: number;
  wireframe?: boolean;
  workerFrameUrl?: string | null;
  theme: ThemeMode;
  onOrbitChange: (yaw: number, pitch: number) => void;
  onMetrics?: (metrics: ViewportMetrics) => void;
}

const VS_SRC = `#version 300 es
precision highp float;
in vec3 aPos;
in vec3 aNorm;
in float aConf;
uniform mat4 uMvp;
uniform mat3 uRot;
uniform vec2 uMotion;
out vec3 vNorm;
out float vDepth;
out float vConf;
out vec2 vMotion;
void main() {
  vec4 clip = uMvp * vec4(aPos, 1.0);
  gl_Position = clip;
  vNorm = normalize(uRot * aNorm);
  vDepth = clamp((clip.z + 1.0) * 0.5, 0.0, 1.0);
  vConf = aConf;
  vMotion = uMotion;
}`;

const FS_SRC = `#version 300 es
precision highp float;
in vec3 vNorm;
in float vDepth;
in float vConf;
in vec2 vMotion;
uniform int uPass;
uniform float uWire;
uniform float uSplit;
uniform float uWidth;
out vec4 outColor;
void main() {
  if (uWire > 0.5) {
    outColor = vec4(0.22, 0.74, 0.97, 0.65);
    return;
  }
  vec3 l = normalize(vec3(0.35, 0.45, 0.85));
  float ndotl = max(dot(normalize(vNorm), l), 0.0);
  vec3 base = mix(vec3(0.18, 0.16, 0.28), vec3(0.22, 0.52, 0.60), step(0.5, vConf));
  vec3 rgb = base * (0.30 + 0.70 * ndotl);
  if (uPass == 1) { // depth
    float d = 1.0 - vDepth;
    outColor = vec4(vec3(d), 1.0);
  } else if (uPass == 2) { // normals
    outColor = vec4(vNorm * 0.5 + 0.5, 1.0);
  } else if (uPass == 3) { // motion
    outColor = vec4(clamp(0.5 + vMotion.x * 2.0, 0.0, 1.0), clamp(0.5 + vMotion.y * 2.0, 0.0, 1.0), 0.35, 1.0);
  } else if (uPass == 4) { // confidence
    vec3 magenta = vec3(0.95, 0.15, 0.85);
    outColor = vec4(mix(magenta, rgb, vConf), 1.0);
  } else if (uPass == 5 && gl_FragCoord.x < uSplit * uWidth) { // ab left side shows confidence/mesh comparison
    outColor = vec4(mix(vec3(0.95, 0.15, 0.85), rgb, vConf), 1.0);
  } else {
    outColor = vec4(rgb, 1.0);
  }
}`;

function buildParametricMesh(jawOpen: number, blink: number) {
  const rows = 14;
  const cols = 22;
  const pos: number[] = [];
  const norm: number[] = [];
  const conf: number[] = [];
  for (let r = 0; r <= rows; r++) {
    const phi = -Math.PI * 0.46 + (Math.PI * 0.92 * r) / rows;
    for (let c = 0; c <= cols; c++) {
      const theta = -Math.PI + (2 * Math.PI * c) / cols;
      const x = 0.68 * Math.cos(phi) * Math.sin(theta);
      let y = 0.88 * Math.sin(phi);
      const z = 0.78 * Math.cos(phi) * Math.cos(theta);
      if (y < -0.15 && z > 0.0) {
        y -= jawOpen * 0.22 * Math.min(1.0, (-0.15 - y) * 2.0);
      }
      if (y > 0.08 && y < 0.35 && z > 0.45 && Math.abs(x) > 0.08 && Math.abs(x) < 0.35) {
        y -= blink * 0.06;
      }
      pos.push(x, y, z);
      const len = Math.hypot(x / 0.68, y / 0.88, z / 0.78) || 1;
      norm.push((x / 0.68) / len, (y / 0.88) / len, (z / 0.78) / len);
      conf.push(z > 0.0 ? 0.92 : 0.14);
    }
  }
  const tris: number[] = [];
  const lines: number[] = [];
  const stride = cols + 1;
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const a = r * stride + c;
      const b = a + 1;
      const d = a + stride;
      const e = d + 1;
      tris.push(a, b, e, a, e, d);
      lines.push(a, b, a, d);
    }
  }
  return {
    pos: new Float32Array(pos),
    norm: new Float32Array(norm),
    conf: new Float32Array(conf),
    tris: new Uint16Array(tris),
    lines: new Uint16Array(lines),
  };
}

function compileShader(gl: WebGL2RenderingContext, type: number, src: string): WebGLShader | null {
  const sh = gl.createShader(type);
  if (!sh) return null;
  gl.shaderSource(sh, src);
  gl.compileShader(sh);
  if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
    gl.deleteShader(sh);
    return null;
  }
  return sh;
}

/**
 * Real-time WebGL2 3D mesh viewport with Canvas2D fallback and live frame latency measurement.
 */
export function ViewportCanvas({
  yawDeg,
  pitchDeg,
  zoom,
  jawOpen,
  blink,
  pass,
  splitPercent,
  wireframe = false,
  workerFrameUrl = null,
  theme,
  onOrbitChange,
  onMetrics,
}: ViewportCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const dragRef = useRef<{ x: number; y: number; yaw: number; pitch: number } | null>(null);
  const prevAnglesRef = useRef<{ yaw: number; pitch: number }>({ yaw: yawDeg, pitch: pitchDeg });
  const glStateRef = useRef<{
    gl: WebGL2RenderingContext;
    prog: WebGLProgram;
    posBuf: WebGLBuffer;
    normBuf: WebGLBuffer;
    confBuf: WebGLBuffer;
    triBuf: WebGLBuffer;
    lineBuf: WebGLBuffer;
  } | null>(null);
  const [backendMode, setBackendMode] = useState<"webgl2" | "canvas2d" | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const t0 = performance.now();

    const dpr = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    const width = Math.max(320, Math.round(rect.width * dpr));
    const height = Math.max(220, Math.round(rect.height * dpr));
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }

    // Attempt WebGL2 initialization on first mount if not already fallen back to 2D.
    if (backendMode !== "canvas2d" && !glStateRef.current) {
      const gl = canvas.getContext("webgl2", { antialias: true, alpha: false });
      if (gl) {
        const vs = compileShader(gl, gl.VERTEX_SHADER, VS_SRC);
        const fs = compileShader(gl, gl.FRAGMENT_SHADER, FS_SRC);
        const prog = vs && fs ? gl.createProgram() : null;
        if (vs && fs && prog) {
          gl.attachShader(prog, vs);
          gl.attachShader(prog, fs);
          gl.linkProgram(prog);
          if (gl.getProgramParameter(prog, gl.LINK_STATUS)) {
            glStateRef.current = {
              gl,
              prog,
              posBuf: gl.createBuffer()!,
              normBuf: gl.createBuffer()!,
              confBuf: gl.createBuffer()!,
              triBuf: gl.createBuffer()!,
              lineBuf: gl.createBuffer()!,
            };
            setBackendMode("webgl2");
          }
        }
      }
      if (!glStateRef.current) {
        setBackendMode("canvas2d");
      }
    }

    const glState = glStateRef.current;
    if (glState) {
      const { gl, prog, posBuf, normBuf, confBuf, triBuf, lineBuf } = glState;
      const mesh = buildParametricMesh(jawOpen, blink);
      gl.viewport(0, 0, width, height);
      if (theme === "dark") {
        gl.clearColor(0.043, 0.055, 0.078, 1.0);
      } else {
        gl.clearColor(0.945, 0.96, 0.98, 1.0);
      }
      gl.enable(gl.DEPTH_TEST);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.useProgram(prog);

      const yaw = (yawDeg * Math.PI) / 180;
      const pitch = (pitchDeg * Math.PI) / 180;
      const cy = Math.cos(yaw);
      const sy = Math.sin(yaw);
      const cp = Math.cos(pitch);
      const sp = Math.sin(pitch);

      // Right-handed rotation R = Rx(pitch) * Ry(yaw)
      const r00 = cy, r01 = 0, r02 = -sy;
      const r10 = sp * sy, r11 = cp, r12 = sp * cy;
      const r20 = cp * sy, r21 = -sp, r22 = cp * cy;
      const aspect = width / Math.max(1, height);
      const sc = 0.72 * zoom;
      const mvp = new Float32Array([
        (r00 * sc) / aspect, r10 * sc, r20 * 0.4, 0,
        (r01 * sc) / aspect, r11 * sc, r21 * 0.4, 0,
        (r02 * sc) / aspect, r12 * sc, r22 * 0.4, 0,
        0, 0, 0, 1,
      ]);
      const rot = new Float32Array([r00, r10, r20, r01, r11, r21, r02, r12, r22]);

      const bindAttr = (name: string, buf: WebGLBuffer, data: Float32Array, size: number) => {
        const loc = gl.getAttribLocation(prog, name);
        if (loc < 0) return;
        gl.bindBuffer(gl.ARRAY_BUFFER, buf);
        gl.bufferData(gl.ARRAY_BUFFER, data, gl.DYNAMIC_DRAW);
        gl.enableVertexAttribArray(loc);
        gl.vertexAttribPointer(loc, size, gl.FLOAT, false, 0, 0);
      };
      bindAttr("aPos", posBuf, mesh.pos, 3);
      bindAttr("aNorm", normBuf, mesh.norm, 3);
      bindAttr("aConf", confBuf, mesh.conf, 1);

      const passCode = pass === "depth" ? 1 : pass === "normals" ? 2 : pass === "motion" ? 3 : pass === "confidence" ? 4 : pass === "ab" ? 5 : 0;
      const dy = (yawDeg - prevAnglesRef.current.yaw) * 0.04;
      const dp = (pitchDeg - prevAnglesRef.current.pitch) * 0.04;
      prevAnglesRef.current = { yaw: yawDeg, pitch: pitchDeg };

      gl.uniformMatrix4fv(gl.getUniformLocation(prog, "uMvp"), false, mvp);
      gl.uniformMatrix3fv(gl.getUniformLocation(prog, "uRot"), false, rot);
      gl.uniform2f(gl.getUniformLocation(prog, "uMotion"), dy, dp);
      gl.uniform1i(gl.getUniformLocation(prog, "uPass"), passCode);
      gl.uniform1f(gl.getUniformLocation(prog, "uWire"), 0.0);
      gl.uniform1f(gl.getUniformLocation(prog, "uSplit"), splitPercent / 100);
      gl.uniform1f(gl.getUniformLocation(prog, "uWidth"), width);

      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, triBuf);
      gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, mesh.tris, gl.STATIC_DRAW);
      gl.drawElements(gl.TRIANGLES, mesh.tris.length, gl.UNSIGNED_SHORT, 0);

      if (wireframe) {
        gl.uniform1f(gl.getUniformLocation(prog, "uWire"), 1.0);
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, lineBuf);
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, mesh.lines, gl.STATIC_DRAW);
        gl.drawElements(gl.LINES, mesh.lines.length, gl.UNSIGNED_SHORT, 0);
      }

      const elapsed = Math.max(0.1, performance.now() - t0);
      onMetrics?.({ backend: "webgl2", frameMs: Number(elapsed.toFixed(2)), fps: Number(Math.min(120, 1000 / elapsed).toFixed(1)) });
      return;
    }

    // Canvas2D fallback when WebGL2 is unavailable (e.g. headless software context)
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const styles = getComputedStyle(document.documentElement);
    const bg = styles.getPropertyValue("--bg-canvas").trim() || "#0B0E14";
    const gridColor = styles.getPropertyValue("--viewport-grid").trim() || "#243044";
    const wireColor = styles.getPropertyValue("--viewport-wire").trim() || "#38BDF8";
    const protectedColor = styles.getPropertyValue("--viewport-protected").trim() || "#2DD4BF";
    const inferredColor = styles.getPropertyValue("--viewport-inferred").trim() || "#C084FC";
    const textColor = styles.getPropertyValue("--text-primary").trim() || "#F3F6FA";

    ctx.save();
    ctx.scale(dpr, dpr);
    const w = width / dpr;
    const h = height / dpr;
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, w, h);
    ctx.strokeStyle = gridColor;
    ctx.lineWidth = 1;
    for (let x = 24; x < w; x += 32) {
      ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke();
    }
    for (let y = 24; y < h; y += 32) {
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
    }

    const cx = w * 0.5;
    const cy = h * 0.5;
    const yaw = (yawDeg * Math.PI) / 180;
    const pitch = (pitchDeg * Math.PI) / 180;
    const scale = 86 * zoom;
    const project = (x: number, y: number, z: number): [number, number] => {
      const x1 = x * Math.cos(yaw) - z * Math.sin(yaw);
      const z1 = x * Math.sin(yaw) + z * Math.cos(yaw);
      const y2 = y * Math.cos(pitch) - z1 * Math.sin(pitch);
      const z2 = y * Math.sin(pitch) + z1 * Math.cos(pitch);
      const persp = 3.2 / Math.max(1.2, 3.2 - z2 * 0.45);
      return [cx + x1 * scale * persp, cy - y2 * scale * persp];
    };

    ctx.lineWidth = 1.5;
    for (let lat = -60; lat <= 60; lat += 30) {
      const phi = (lat * Math.PI) / 180;
      const r = Math.cos(phi) * 0.72;
      const y = Math.sin(phi) * 0.92;
      ctx.beginPath();
      ctx.strokeStyle = lat < -20 ? inferredColor : wireColor;
      for (let lon = 0; lon <= 360; lon += 15) {
        const theta = (lon * Math.PI) / 180;
        const p = project(Math.cos(theta) * r, y, Math.sin(theta) * r * 0.88);
        if (lon === 0) ctx.moveTo(p[0], p[1]); else ctx.lineTo(p[0], p[1]);
      }
      ctx.stroke();
    }
    const eyeScale = Math.max(0.15, 1 - blink * 0.85);
    ctx.strokeStyle = protectedColor;
    for (const m of [project(-0.24, 0.18, 0.62), project(0.24, 0.18, 0.62)]) {
      ctx.beginPath(); ctx.ellipse(m[0], m[1], 10 * zoom, 6 * zoom * eyeScale, 0, 0, Math.PI * 2); ctx.stroke();
    }
    const jawM = project(0, -0.34 - jawOpen * 0.16, 0.58);
    ctx.beginPath(); ctx.ellipse(jawM[0], jawM[1], 14 * zoom, (3 + jawOpen * 10) * zoom, 0, 0, Math.PI * 2); ctx.stroke();

    ctx.fillStyle = textColor;
    ctx.font = "11px monospace";
    ctx.fillText(`PASS: ${pass.toUpperCase()} · GEOMETRIC CALIBRATION RIG (2D FALLBACK)`, 12, 22);
    ctx.restore();

    const elapsed = Math.max(0.1, performance.now() - t0);
    onMetrics?.({ backend: "canvas2d", frameMs: Number(elapsed.toFixed(2)), fps: Number(Math.min(120, 1000 / elapsed).toFixed(1)) });
  }, [yawDeg, pitchDeg, zoom, jawOpen, blink, pass, splitPercent, wireframe, theme, backendMode, onMetrics]);

  return (
    <div style={{ position: "relative", width: "100%", height: "100%" }}>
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
        onPointerUp={() => { dragRef.current = null; }}
        onPointerLeave={() => { dragRef.current = null; }}
      />
      {workerFrameUrl && (
        <img
          src={workerFrameUrl}
          alt="Worker rendered mesh-texture preview"
          style={{
            position: "absolute",
            right: "0.75rem",
            bottom: "0.75rem",
            width: "160px",
            height: "120px",
            objectFit: "cover",
            borderRadius: "6px",
            border: "1px solid var(--border-strong)",
          }}
        />
      )}
    </div>
  );
}
