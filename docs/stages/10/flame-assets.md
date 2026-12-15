# Stage 10 FLAME assets: what was supplied, what is pinned, what is still needed

> Superseded in part: `scripts/convert_flame.py` and the quarantined `flame-2023-open` runtime entry described below were replaced by `scripts/convert_chehra.py` and `chehra-head`; `flame-2023-open` is now a provenance-only `rejected` entry pinning the upstream pickle. See [chehra-head.md](chehra-head.md). The audit of the six upstream files and their licences still stands.

Date 2026-12-15. Supplied by the owner in `G:\test file` (never copied into Git). Handled by Claude Sonnet 5.5.

## Files and licences

Licence per the MPI page `flame.is.tue.mpg.de/modellicense.html`, read 2026-12-15 (no version or date shown on the page; footer 2020): FLAME 2017, 2019, 2020 and 2023 are under the **Academic Model License** (non-commercial research, single user, no redistribution, commercial use needs a separate agreement). Only **FLAME 2023 Open** is CC BY 4.0, with added bans on pornographic use and on fake, libelous, misleading or defamatory content (peer-reviewed scientific analysis excepted), plus an obligation to cite the FLAME paper.

| File | SHA-256 | Size | Verdict |
|---|---|---|---|
| `flame2023_Open.pkl` | `e75a0990728ba038c7da2a420ae4396f7ddd7781366c13026066c5b24f127623` | 53,023,668 | Pinned as the only candidate source. Still quarantined. |
| `FLAME2023/flame2023.pkl` | `8fb1af0db1abb51053ead8fd1f2624a63d01c9602f4a4fb4ea23bd2c82017fa0` | 53,023,716 | Rejected (academic) |
| `FLAME2023/flame2023_no_jaw.pkl` | `b291fcd16870f63f95586331c8f98080f486dd5c4b38e4ad40d5be030c5920a9` | 53,023,716 | Rejected (academic) |
| `FLAME2020/female_model.pkl` | `efee38e24c9f9f7cc01120a5a48201a787e97e6e20af455747fd60f3dc06eb68` | 53,023,716 | Rejected (academic) |
| `FLAME2020/generic_model.pkl` | `efcd14cc4a69f3a3d9af8ded80146b5b6b50df3bd74cf69108213b144eba725b` | 53,023,716 | Rejected (academic) |
| `FLAME2020/male_model.pkl` | `5a996eaca4b56b03a0c2907f7dfa3a92680d965fd190d345a7e588f6fa017d1b` | 53,023,716 | Rejected (academic) |

The two `Readme.pdf` files only point to the licence page. `harjot.*` and `k1.mp4` in that folder are not FLAME assets and were not opened.

## Changes

- `registry/models.json` (2026-12-15.2): `flame-2023-open` gains `source_artifact` (the pinned pickle) and `rejected_sources` (the five academic hashes with reason); runtime filename is now `flame2023_Open.safetensors`; `sha256` and `size` stay `null`; status stays `quarantined`. SBOM regenerated.
- `scripts/convert_flame.py`: converts only the pinned source. A restricted unpickler resolves three globals (array rebuild, dtype, a sparse-matrix stub) and blocks everything else, scipy is never imported, the output is deterministic and is re-checked with the installer's own safetensors inspector. It refuses unknown bytes, the five academic files, non-finite data, bad shapes, out-of-range faces and inside-out or mirrored meshes.
- `tests/calibration/test_flame_conversion.py`: 7 tests, 2 of them against the real files when `CHEHRA_FLAME_TEST_DIR` is set.

## Evidence (exit 0 unless noted)

- Static scan of the Open pickle (`pickletools`, nothing executed): only 3 `STACK_GLOBAL` targets: `numpy.core.numeric._frombuffer`, `numpy.dtype`, `scipy.sparse._csc.csc_matrix`. No `os`, `builtins` or `subprocess`.
- `python -I scripts/convert_flame.py` on the real Open file (pinned-runtime venv): exit 0, output 48,461,392 bytes, SHA-256 `e079270fab93c4079b5c7c158ca875b53b20d6a3deb473df950ed4056f1219f8`; a second run produced identical bytes. This is a geometry-only intermediate, **not** a registry pin (see needs below).
- All five academic files: exit 1 with the academic-licence reason.
- Real geometry (5023 vertices, 9976 faces, 300 shape + 100 expression components): signed volume +0.003856 m^3 (outward counter-clockwise), head about 0.22 m wide, nose tip at +Z with x about 0, dense head above a sparse neck (+Y up). This matches `docs/decisions/0003-coordinates.md` on the real asset, not only on synthetic data.
- Suites on this checkout: calibration 16 (2 skipped without the env var, 7/7 with `CHEHRA_FLAME_TEST_DIR`), reference 36, project 36 (1 skipped), ipc 12, registry 31, scheduler 9, charter 9; `scan_secrets.py` 0; OSV scan 459 packages, 0 findings.

## Still needed before FLAME can be approved (nothing here is enabled)

1. **Owner decision on the added restrictions.** Chehra must not produce fake, misleading or defamatory output or pornographic material using FLAME; the owner has to accept that for the product's labelled-output use. Until recorded, status stays `quarantined`.
2. **Landmark and contour correspondence.** The pickle holds geometry only. Stage 10 needs vertex ids for the landmarks it fits (and a mapping from the MediaPipe landmarks it observes), a contour set and an eye pair. No such file was supplied, so none was invented. A reviewed embedding (for example the FLAME-Universe 68-point static embedding plus a MediaPipe mapping) must be supplied and licence-checked.
3. **Final pin.** Once item 2 is added to the converted file, hash it, put sha256/size into the registry, set `approved`, and sign the manifest. No release signing key exists yet, so installs and the signed loader stay disabled.
4. **Held-out real-view reprojection** on authorized captures, as before.

## Rollback

`git revert` this commit. The owner's files were only read.
