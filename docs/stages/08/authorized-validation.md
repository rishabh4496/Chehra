# Stage 08 authorized validation

The owner explicitly confirmed that all subjects in the supplied local media consent to Stage 08 local analysis on 2026-12-15. Media, filenames, paths and digests are excluded from this record and from Git. The test bound the private configuration to the input SHA-256 values. No identity documents were collected.

## Results

| Check | Exit | Observation |
| --- | --- | --- |
| Exploratory pinned CPU runtime and signed-model analysis | 1, interrupted after results and hash output | One image produced one face. The first 24 seconds of the video produced 12 samples and 10 face detections. Both front and left three-quarter bins were observed in exploratory review. The subsequent browser test exited 0. This does not verify identity. |
| `python -B -m unittest tests.e2e.test_project_ui.ProjectUiTests.test_authorized_reference_review -v` | 0 | One Playwright test against the real worker. Confirmed a reference, saw nonzero coverage, rejected a separate reference, and saw a blurred derivative rejected for selection with a visible reason. No external browser requests were observed. Original hashes matched before and after. |
| Real landmark and detector outputs | 0 | The landmark provider returned no per-landmark confidence. The separately labelled detector score came from the detector inside the verified task bundle. A local blur derivative produced the expected quality reason. |
| Mirrored yaw geometry probe | 0 | Sixteen samples with sufficient yaw and nose offset had matching signs. This checks consistency with image coordinates, not absolute angle accuracy. |
| Reference / project / IPC / registry / scheduler / charter suites | 0 | 21 / 36 / 12 / 31 / 9 / 9 cases. Project had 34 passes and two skips. |
| `npm.cmd run build --prefix apps/desktop` | 0 | TypeScript and Vite built 31 modules. |
| `python -B scripts/scan_secrets.py` and `git diff --check` | 0 | No secret findings or whitespace errors. |

The first project run failed because Windows denied creation of a junction fixture. A direct `mklink /J` probe returned access denied. The rerun used the existing `CHEHRA_TEST_ALLOW_MISSING_JUNCTION=1` option. The junction security test and symlink test remain unverified on this host. The first browser attempt used a stale build and failed to find the new score label. Rebuilding fixed that failure.

## Reproduction and limits

Use `CHEHRA_STAGE08_AUTHORIZED_CONFIG` to point to a private UTF-8 JSON file with `confirmed` set to true, `scope` set to `local_reference_analysis`, `source_directory`, `reference_name`, `reject_name`, optional `blurred_name`, and a `sha256` map of those filenames to their digests. The reference and rejection are deliberate test selections, not automated identity judgments. The source directory must contain exactly those supported media files. Supply the pinned runtime, Playwright, a built desktop and separately provisioned signed-model trust. The test is skipped without the private configuration. The test used a temporary signing key and temporary local copies, which were removed afterward.

The provided `.fsz` file is not a supported import format and was not decoded. Absolute angle labels, right-side real capture, threshold calibration across subjects and native Tauri/hosted CI remain unverified. The video sampler only examines the first 24 seconds. Detector confidence is distinct from landmark confidence. Production model trust remains operator-provisioned.

Rollback by reverting implementation commit `d4a77b006cc2c8e3f6273c6d20ff8fdee7761087` and the following handoff commit. Original source files were untouched. No private media or test keys belong in Git.
