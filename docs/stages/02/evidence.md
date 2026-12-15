# Stage 02 evidence

## Independent review correction

The independent reviewer identified SA-1B research-only training terms in the SAM 2 paper and Meta data card. SAM 2.1 is now quarantined. The registry, licensing decision, audit, notices, SBOM and regression test were updated. The approved set contains only the two MediaPipe tasks.

The following checks ran after the correction.

- Charter tests passed 9/9, exit 0.
- Registry tests passed 13/13, exit 0.
- Registry check reported 2 approved of 15 audited, exit 0.
- Installing `sam2.1-hiera-small` returned exit 1 with the quarantine reason.
- `git diff --check` exited 0 with a Windows line-ending warning.

The independent Codex re-review approved the corrected contents. See [review.md](review.md).

Staging the corrected files returned exit 128 because Git could not create `.git/index.lock`. The approval and corrections remain in the working tree.

## Original implementation evidence

The following results describe commit `523a167` before SAM quarantine. Its three-component notices, SBOM and SAM import results are historical. The corrected registry has two approved components.

Recorded 2026-12-15 by the Claude Opus 5.5 Stage 02 session in `G:\pinokio\api\Chehra` on `main`. `git worktree list --porcelain` showed one worktree at `0235730`. Session token totals were not exposed, so `token_usage` is `null`.

## Gate

Stage 01 had an owner-authorized Codex fallback approval. Its only blocker was the commit, which is `0235730`. The owner then instructed Stage 02 to begin, so Stage 01 is recorded as closed in PROJECT_STATE.json `previous_stage`.

## Audit sources

- **License pages:** read through a web-fetch agent and through the GitHub and Hugging Face APIs. The URLs are in each registry entry's `license.evidence`. The basis is in [audit.md](audit.md).
- **MediaPipe model cards:** fetched from `storage.googleapis.com/mediapipe-assets/` and read with `pdftotext`. All four state "Apache License, Version 2.0". SHA-256 prefixes:
  - BlazeFace SR `cd335c06fc0de780`
  - Face Mesh V2 `c6add060f4ebfb37`
  - Blendshape V2 `c8e9cf60a39998f4`
  - Hand Tracking `43127ff8a92e2271`
- **Depth Anything V2 training sets:** taken from the paper (arXiv 2406.09414). The Virtual KITTI 2 terms page returned 404 and stays unverified.
- **Not read:** the DIS5K terms PDF (unreadable through GitHub), the FLAME files (login required), the Flickr2K and OST terms, and the SA-1B terms.

## Artifact hashes

The owner approved downloading the three candidates into the git-ignored `.cache/downloads/`. `curl` exited 0 for each file.

| File | Bytes | SHA-256 | Independent check |
| --- | --- | --- | --- |
| face_landmarker.task | 3758596 | 64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff | MD5 `sOcnSQehZEQE/vZrKN1thQ==` equals GCS `x-goog-hash` |
| hand_landmarker.task | 7819105 | fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1 | MD5 `FTGEMOo4UWcP6ZFBFqnPrQ==` equals GCS `x-goog-hash` |
| sam2.1_hiera_small.pt | 184416285 | 6d1aa6f30de5c92224f8172114de081d104bbd23dd9dc5c58996f0cad5dc4d38 | 8 MiB multipart MD5 `705c3784f365637c2138c49ad33d98db-22` equals server ETag |

The Hugging Face hashes for the quarantined Depth Anything V2 Small and BiRefNet come from the Hub LFS metadata at the pinned revisions. Those files were not downloaded.

## Commands and results

| Command | Exit | Result |
| --- | --- | --- |
| `python scripts/models.py check` | 0 | 3 approved of 15 audited |
| `python scripts/models.py sbom > registry/sbom.cdx.json` | 0 | CycloneDX 1.5, 3 components |
| `python scripts/models.py notices > THIRD_PARTY_NOTICES.md` | 0 | 3 approved artifacts |
| `python -m unittest discover -s tests/registry -v` | 0 | 13 tests OK |
| `python -m unittest discover -s tests/charter -v` | 0 | 9 tests OK (after this file existed) |
| `models.py import --dest <tmp> <3 cached files>` | 0 | 3 installed; re-import reported `present` |
| `models.py install --dest <tmp> mediapipe-face-landmarker mediapipe-hand-landmarker` | 0 | Live download from GCS, 2 installed, no `.part` left |
| `models.py install` for depth-anything-v2-small, cotracker3, flame-2023-open and not-a-model | 1 each | Refused with status and reason, no request made |
| `models.py import` of face_landmarker.task with one flipped byte | 1 | Refused (hash not in registry), nothing written |
| `git diff --check` | 0 | CRLF conversion warnings only |

The registry tests use a loopback fixture server. They cover:

- a clean install that requests only the approved URL
- refusal of quarantined, rejected and unknown ids
- deleting a corrupted download
- resuming an interrupted transfer with `Range`
- restarting when the server ignores `Range`
- re-downloading a corrupt complete partial
- the idempotent `present` result
- the disk-space check before any request
- offline import accept and refuse
- validation of NC licenses, malformed hashes, sizes, path traversal and plain HTTP
- that the committed SBOM and notices are current

## Defect found and fixed

The resume test failed first with `[] != ['.good.bin.part']`. `http.client` returns short reads when a connection drops, so the verifier hashed the partial file, called it corrupt and deleted it, and resume never happened. The fix raises a resumable "transfer stopped ... rerun to resume" error and keeps the part file. The test now asserts that message.

## Limitations

- SAM 2.1 was hashed from one download. A full live `install` of SAM through the verifier was not repeated, because the offline import covered the same bytes.
- There is no transitive library SBOM until the Stage 04 lockfile exists. Syft and OSV-Scanner are not installed.
- Signed manifests and installer hardening are Stage 03 work.
- Quarantine decisions need qualified legal review to be lifted.

## Rollback

`git revert` the Stage 02 commit. Delete `.cache/downloads/` and any `models/weights/` install, which are local, ignored model bytes.

## Corrected closure

The approved correction is recorded in `db3ec1e1ceb57067518566b7da2e6d1b23675476`. Final registry counts are 2 approved, 4 quarantined and 9 rejected. The independent re-review passed 9 charter and 13 registry tests. Earlier counts in the command table describe the initial audit before SAM was quarantined. Local Git staging returned exit 128 because the sandbox denied `.git/index.lock`.
