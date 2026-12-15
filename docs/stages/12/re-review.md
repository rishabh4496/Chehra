# Stage 12 re-review: fixes for the first review

Reviewer: Claude Sonnet 5.5, fresh context, separate detached checkout (HEAD ebf7384), effort not verifiable. Not the author (Claude Opus 5.5). Preferred reviewer Sol 6.2 High unavailable per the owner's arrangement.

## Verdict: APPROVED WITH LIMITATIONS

Scope is the mesh-texture path. The full Stage 12 gate is still NOT met: real-media acceptance and the Gaussian avatar remain blocked.

## Checked

I reviewed `git diff 7493767 ebf7384`. No real media was run or viewed.

- Finding 1 (private outputs): fixed. `.gitignore` covers identity files, and `private_output` refuses `--out` inside the repo unless under `.cache`. I probed `.cache/../docs` and `.cachefoo`; both are refused.
- Finding 2 (OverflowError): fixed. The loader catches `TypeError` and `OverflowError` and raises `CalibrationError`.
- Finding 3 (save/load cell mismatch): fixed. `MAX_CELL` is shared by `for_faces`, `save_identity` and `load_identity`.
- Finding 4 (color range): partly fixed. Negative color is refused, but there is no upper bound. This is acceptable because linear light may exceed 1 after gains.
- Finding 7 (consent): fixed in the way the evidence states. `subject_authorization` runs in `run` before `prepare`, which is before any decode. It requires `authorized_by: "subject"`, a reference, a purpose, a date, the operation and a video-hash binding. It is operator-supplied, so it cannot prove identity, and the evidence says so. The hard-coded "owner-confirmed" strings are gone.
- Findings 5, 6, 8 and 9 are accurately listed as open in `evidence.md`.

## Commands (exit codes)

Texture 0 (21 ran, system and pinned venv); calibration 0 (46, 3 skipped); reference 0 (36); ipc 0 (12); registry 0 (33); scheduler 0 (9); charter 0 (9); project with `CHEHRA_TEST_ALLOW_MISSING_JUNCTION=1` 0 (36, 1 skipped).

Mutations, each restored with `git checkout`:

| Mutation | Result |
| --- | --- |
| `authorized_by` check off | caught (exit 1) |
| Video-hash binding off | caught |
| Operation check off | caught |
| `.cache` exemption inverted | caught (3 failures) |
| Color-range check off | caught |
| `for_faces` cell cap off | caught |
| `subject_authorization` call removed from `run` | caught |
| Remove `identity.npz` from `.gitignore` | SURVIVES |

## Findings

1. Non-blocking, `tests/texture/test_evaluate_texture.py` (the `git check-ignore` path list): the `identity.npz` ignore rule is untested. The path `exports/x/identity/identity.npz` is already ignored through `exports/`. Use `docs/identity/identity.npz`.
2. Non-blocking, `scripts/evaluate_texture.py` (the video-hash comparison in `subject_authorization`): if both `video_sha256` values are missing, `None == None` passes (probed). `prepare` then refuses, so no media is decoded, but the check should reject a missing hash itself.
3. Non-blocking: `private_output` does not check ignore status inside `.cache`, which is acceptable because `.cache/` is ignored.

No blocking findings.

## Not verified

`evaluate_texture.run` end to end, real media, subject authenticity, the Gaussian avatar, and the Stage 10 and 11 re-validation.
