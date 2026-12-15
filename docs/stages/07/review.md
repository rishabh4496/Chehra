# Stage 07 independent review

**Verdict: CHANGES REQUIRED** for `378376f37bd0fcc5707e7713a3e63a2c44863c89` and its implementation commit `a5c1c3293f0cb963b54459a852715d07850b550a`.

An independent Codex GPT-6.2 Sol reviewer examined the committed Stage 07 implementation in a read-only review. The preferred reviewer is Sol 6.2 Medium. The exact effort was unavailable, so this review uses the owner-authorized Codex fallback. Input and output token totals were unavailable.

## Blocking findings

| Area | Finding | Required correction |
| --- | --- | --- |
| Crash recovery | `Project.open` validates the saved database identity but does not verify that the recovered working database has the same identity. | Validate the recovered identity before making it active. Preserve both databases when recovery is refused. |
| Save As and project isolation | `Project.save_as` silently skips referenced media when the source file is missing. It can also share writable storage through hard links. | Validate referenced media and use independent destination storage. A failed copy must preserve the original project and leave no successful-looking copy. |
| Media import integrity | `Project.import_media` trusts an existing hash-named file before making its thumbnail. | Verify the reused file's type, link status and content hash first. |
| Project locking | Lock acquisition can misclassify a lock in the process of being written as stale. | Prevent any second opener from removing a lock while the first opener is acquiring it. |
| IPC response bounds | The project media list has no response bound, and several operations return the whole list after changing state. The desktop transport rejects frames over 64 KiB. | Bound responses, paginate media and keep successful mutations observable without disconnecting the worker. |

The Stage 06 [owner-stated approval](../06/approval.md) authorized beginning Stage 07. The separate approval record for the corrected Stage 06 branch is still missing. Keep that distinction in the closure record.

## Evidence

| Check | Exit | Result |
| --- | --- | --- |
| `python -B -m unittest discover -s tests/project -q` | 1 | 34 cases, 32 passed, one symlink case skipped and one junction fixture setup error. The managed sandbox denied junction creation before the test assertion. |
| `python -B -m unittest discover -s tests/ipc -q` | 0 | 12 passed with the cached Rust toolchain and supervisor build. |
| `python -B -m unittest discover -s tests/charter -q` | 0 | 9 passed. |
| Tracked secret scan | 0 | Passed. |

The findings above come from source inspection. A native desktop window and the browser tests were not rerun for this re-review. Hosted CI was still pending when checked. Stage 08 remains gated until Stage 07 corrections are independently approved.
