# Stage 18 evidence — Portable `.faceset3d` identity library

Branch: `stage/13-skin-appearance` (Stage 18 milestone).
Status: **APPROVED_WITH_LIMITATIONS** (synthetic assets; `gaussian_state.supported=False` consistent with Stage 12 PyTorch/gsplat runtime blocker).

## Implemented (`workers/python/faceset3d.py`)
- `export_faceset`: atomic export via `tempfile.mkstemp` + `os.fsync` + `os.replace`, writing `manifest.json`, `identity/arrays.npz` (no pickle), and `views/*.png` with SHA-256 checksums, `provenance`, `model_versions`, and `gaussian_state`.
- `import_faceset`: streamed chunked decompression (`_stream_read_zip_entry`) enforcing actual byte counts against entry caps, total uncompressed caps, `info.file_size`, and compression ratio; symlink/junction ancestor checks (`_reject_links`); strict JSON (rejecting `NaN`/duplicate keys); inner NPZ zip inspection + `allow_pickle=False`; view image dimension & provenance validation.
- `migrate_manifest`: migrates v1 `.faceset3d` archives to v2.
- `delete_faceset`: requires `confirmed=True` and refuses links/non-`.faceset3d` targets.

## Validation
- `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/faceset3d -v`: 2/2 passed (diffuse + appearance round-trip at `atol=1e-12`, v1 archive migration, traversal variants, symlink entries, zip-bomb/spoofed stream abort, pickled NPZ, tampered checksum, unlisted entries, `NaN` JSON, missing manifest, link rejection), exit 0.
- Independent read-only re-review (`research` subagent `ca011aae`): `APPROVED_WITH_LIMITATIONS`.
