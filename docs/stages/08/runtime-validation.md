# Stage 08 runtime validation follow-up

The local correction worktree is `G:\workspace\Chehra-stage08-fix` on `stage/08-fix-local`. All 14 changed blobs from published head `3334cfb6a9a2cc8656d0557800deb2159bfe7831` were verified against GitHub before the local import commit.

| Check | Exit | Result |
| --- | --- | --- |
| `python -B scripts/runtime_lock.py verify <cached-wheel-directory>` | 0 | All 19 cached wheel filenames, sizes, and SHA-256 digests matched the committed lock. |
| Offline pip install with `--require-hashes --only-binary=:all:` | 0 | Installed 19 wheels into the ignored stage virtual environment. MediaPipe 1.4.0, NumPy 2.5.5 and Pillow 13.0.0 imported successfully. |
| Signed-model CPU runtime smoke | 0 | The existing installer verified a detached signature and the approved Face Landmarker bundle. An ephemeral local test signer was used. The actual detector rejected a generated no-face PNG. SHA-256 of the original and stored bytes matched and all coverage counts stayed zero. |
| Playwright real-worker detector smoke | 0 | The authenticated desktop bridge used the pinned runtime and signed model. Analyze visibly rejected the generated no-face PNG with five empty coverage bins. The source file was unchanged. |
| `python -B -m unittest discover -s tests/reference -q` using the pinned runtime | 0 | All 19 tests passed, including preservation of pre-existing media when removing a capture set's newly imported media. |
| Project and charter | 0 | Project suite ran 36 cases, with 34 passes and two sandbox-related fixture skips. All nine charter tests passed. |
| `npm.cmd run build --prefix apps/desktop` | 0 | TypeScript and Vite built 31 modules using the existing locked frontend packages. |

The optional removal control applies to media the current reference set imported into the project. The clear operation leaves pre-existing project media and external source files in place. Save and close run normal project persistence and cleanup. Legacy reference sets without recorded ownership cannot remove media through this control.

The supplied `G:\pinokio\api\Chehra` root had no image or video files in its tests, docs or cache and no authorized fixture directory. The consent policy document does not identify individual fixture permissions. No independent Stage 08 approval was requested for this incomplete gate. Real yaw orientation, landmark confidence, mixed-subject rejection and non-zero coverage still need consent-cleared captures. The ephemeral signer qualifies only the test configuration. Production trust remains an operator provision.

Roll back by reverting the local corrective commit. The downloaded wheels, installed model, virtual environment and test keys are excluded from Git. The temporary signer was removed on test exit. Token totals were unavailable.
