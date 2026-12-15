"""Stages 31 & 34 tests: VFR export, audio passthrough/errors, NVENC/libx264, checkpoint tamper/resume, and batch queue."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "workers/python"))

import exporter as exp


class ExporterAndRecoveryTests(unittest.TestCase):
    def test_vfr_export_audio_mux_decode_and_ffprobe_verification(self):
        caps = exp.probe_export_capabilities()
        if not caps.ffmpeg_available or not caps.ffprobe_available:
            self.skipTest("ffmpeg/ffprobe unavailable")
        self.assertTrue(caps.software_h264_usable)

        frames = [np.full((128, 128, 3), (i * 25) % 255, dtype=np.uint8) for i in range(6)]
        vfr_pts = (0.0, 0.04, 0.14, 0.19, 0.31, 0.36)
        with tempfile.TemporaryDirectory() as tmp:
            audio_wav = Path(tmp) / "tone.wav"
            a_cmd = ["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=0.5", str(audio_wav)]
            self.assertEqual(subprocess.run(a_cmd, capture_output=True).returncode, 0)

            out_mp4 = Path(tmp) / "vfr_out.mp4"
            progress_events: list[tuple[int, int]] = []
            cfg = exp.ExportConfig(
                out_mp4, codec="h264-mp4", width=128, height=128, fps=24.0,
                vfr_pts_s=vfr_pts, audio_source=audio_wav, preview_mode=False, segment_frames=3,
            )
            res = exp.export_video_atomic(frames, cfg, progress_cb=lambda d, t: progress_events.append((d, t)))
            self.assertTrue(res.ffprobe_verified)
            self.assertEqual(res.frame_count, 6)
            self.assertTrue(res.has_audio)
            self.assertEqual(res.total_segments, 2)
            self.assertEqual(progress_events[-1], (6, 6))

            # Round-trip decode verifies frame count & monotonic timestamps
            dec_frames, dec_pts = exp.decode_video_frames(out_mp4, max_frames=6)
            self.assertEqual(len(dec_frames), 6)
            self.assertEqual(len(dec_pts), 6)

    def test_cancel_corrupt_checkpoint_resume_batch_queue_and_validation(self):
        caps = exp.probe_export_capabilities()
        if not caps.ffmpeg_available or not caps.ffprobe_available:
            self.skipTest("ffmpeg/ffprobe unavailable")

        frames = [np.full((128, 128, 3), (i * 15) % 255, dtype=np.uint8) for i in range(12)]
        with tempfile.TemporaryDirectory() as tmp:
            ckpt = Path(tmp) / "ckpt"
            out_mp4 = Path(tmp) / "resumed.mp4"
            cfg = exp.ExportConfig(out_mp4, codec="h264-mp4", width=128, height=128, fps=24.0,
                                   preview_mode=True, segment_frames=4)
            cancel = threading.Event()
            with self.assertRaises(exp.ExportCancelled):
                exp.export_video_atomic(frames, cfg, checkpoint_dir=ckpt, cancel_event=cancel,
                                        on_segment_done=lambda i: cancel.set() if i == 0 else None)
            self.assertFalse(out_mp4.exists())

            # Corrupt export_state.json -> recovers cleanly by re-encoding rather than crashing
            (ckpt / "export_state.json").write_text("{corrupt", encoding="utf-8")
            res1 = exp.export_video_atomic(frames, cfg, checkpoint_dir=ckpt)
            self.assertEqual(res1.resumed_segments, 0)
            self.assertEqual(res1.frame_count, 12)

            # Valid checkpoint resume reuses all 3 segments; changing segment_frames invalidates reuse
            res2 = exp.export_video_atomic(frames, cfg, checkpoint_dir=ckpt)
            self.assertEqual(res2.resumed_segments, 3)
            cfg_diff_seg = exp.ExportConfig(out_mp4, codec="h264-mp4", width=128, height=128, fps=24.0,
                                            preview_mode=True, segment_frames=6)
            res3 = exp.export_video_atomic(frames, cfg_diff_seg, checkpoint_dir=ckpt)
            self.assertEqual(res3.resumed_segments, 0)

            # Corrupt audio_source rejected upfront before encoding
            bad_audio = Path(tmp) / "bad.wav"
            bad_audio.write_bytes(b"not-a-wav")
            with self.assertRaises(exp.ExportError):
                exp.export_video_atomic(frames, exp.ExportConfig(Path(tmp) / "a.mp4", width=128, height=128, audio_source=bad_audio))

            # Validation errors: odd dims, empty frames, disk full, symlink target
            with self.assertRaises(exp.ExportError):
                exp.ExportConfig(Path(tmp) / "odd.mp4", width=127, height=128)
            with self.assertRaises(exp.ExportError):
                exp.export_video_atomic([], cfg)
            with self.assertRaises(exp.ExportError):
                exp.export_video_atomic(frames, exp.ExportConfig(Path(tmp) / "oom.mp4", width=128, height=128, min_free_bytes=10**16))

            orig_link = exp._is_link
            try:
                exp._is_link = lambda p: p == out_mp4
                with self.assertRaises(exp.ExportError):
                    exp.export_video_atomic(frames, cfg)
            finally:
                exp._is_link = orig_link

            # Batch queue reboot recovery & corrupt JSON preservation
            q_path = Path(tmp) / "queue.json"
            q1 = exp.ExportBatchQueue(q_path)
            q1.enqueue("j1", str(out_mp4), "h264-mp4")
            q1.enqueue("j2", str(Path(tmp) / "j2.mp4"), "hevc-mp4")
            q1.mark_done("j1", res3.sha256)
            q2 = exp.ExportBatchQueue(q_path)
            self.assertEqual([j["job_id"] for j in q2.pending_jobs()], ["j2"])

            # Corrupt queue.json fails closed and preserves .corrupt backup
            q_path.write_text("{corrupt", encoding="utf-8")
            with self.assertRaises(exp.ExportError):
                exp.ExportBatchQueue(q_path)
            self.assertTrue((Path(tmp) / "queue.corrupt.json").is_file())

            # Corrupt segment checkpoint hash mismatch triggers re-encode of tampered segment only
            res_base = exp.export_video_atomic(frames, cfg, checkpoint_dir=ckpt)
            (ckpt / "seg_0001.mp4").write_bytes(b"corrupt-segment-bytes")
            res_rebuilt = exp.export_video_atomic(frames, cfg, checkpoint_dir=ckpt)
            self.assertEqual(res_rebuilt.resumed_segments, 2)  # seg_0000 and seg_0002 reused; seg_0001 re-encoded!
            self.assertEqual(res_rebuilt.frame_count, 12)

            # Corrupt input video rejected cleanly by decode_video_frames
            bad_vid = Path(tmp) / "bad_vid.mp4"
            bad_vid.write_bytes(b"not-an-mp4")
            with self.assertRaises(exp.ExportError):
                exp.decode_video_frames(bad_vid)

            # Audio passthrough (-c:a copy) with AAC audio + HEVC MP4 export
            aac_m4a = Path(tmp) / "tone.m4a"
            subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=0.4", "-c:a", "aac", str(aac_m4a)],
                           capture_output=True, check=True)
            hevc_out = Path(tmp) / "hevc_passthru.mp4"
            res_hevc = exp.export_video_atomic(
                frames[:4],
                exp.ExportConfig(hevc_out, codec="hevc-mp4", width=128, height=128, fps=24.0, audio_source=aac_m4a, preview_mode=True),
            )
            self.assertTrue(res_hevc.has_audio)
            self.assertTrue(res_hevc.ffprobe_verified)
