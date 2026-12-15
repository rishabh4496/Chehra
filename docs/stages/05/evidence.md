# Stage 05 evidence

The Stage 04 [independent re-review](../04/re-review.md) approved the corrected build. Stage 05 was implemented on `stage/05-hardware-scheduler` at `G:\workspace\Chehra-stage05`. The worktree and owner were verified before editing.

| Check | Exit | Observed result |
| --- | --- | --- |
| `python -B -m workers.python.hardware` | 0 | Saved the [live probe](hardware.json). Windows, Intel Core i9-14900K, 32 logical CPUs, 34,028,146,688 bytes installed RAM and 145,999,622,144 free bytes on the probed disk. NVIDIA GeForce RTX 4070, driver 621.40, 12,282 MiB total FB memory from nvidia-smi. CUDA driver fill and synchronous readback of 16 bytes matched exactly. |
| Synthetic software H.264 codec smoke | 0, 0 | FFmpeg encoded one 32 × 32 generated frame via libx264, then decoded it via h264 to 1,536 raw YUV420P bytes. No media fixture was retained. |
| Initial `python -B -m unittest discover -s tests/scheduler -v` | 1 | Tests were written before implementation. The scheduler module did not yet exist. |
| Final scheduler suite | 0 | Nine tests passed. Simulated CUDA OOM unloads the attempt and retries once on CPU. A second failure and an in-flight cancellation preserved the original project bytes and removed the temporary output. A subsequent job succeeded. Bounded admission, VRAM budgets, CUDA preference and unavailable-device fallback also passed. |
| IPC, registry and charter suites | 0 | 7 IPC, 27 registry and 9 charter tests passed. |
| `git diff --check`, staged diff check and tracked secret scan | 0 | No whitespace errors or detected credentials. |

## Design and limits

The scheduler accepts a bounded FIFO of waiting jobs and runs one stage at a time per worker. A CUDA stage supplies a positive VRAM estimate and a context manager that owns its resources for one attempt. Admission is limited by the configured cap and a fresh free-memory callback minus the reserve. The scheduler serializes its own jobs. External GPU allocations can still cause OOM.

Missing CUDA, admission over budget and CUDA OOM are explicit CPU downgrade reasons. The same-directory temporary file is flushed and atomically replaced only after the stage unloads. Cancellation is cooperative during execution and serialized with publication. Callers own the destination and its parent directory. The transaction covers a single output file.

The Windows diagnostic uses the installed NVIDIA driver and selects visible CUDA ordinal zero. The live result verifies the driver, tiny allocation and synchronous transfer. It supplies no model compatibility, inference, performance, hardware codec or multi-GPU qualification. FFmpeg lists build-advertised capabilities separately. DirectML, ROCm and Metal were not enabled. Pinned memory and asynchronous copies were not measured and were left disabled. The project adds no Python dependency or redistributed binary. The CI workflow exercises the deterministic scheduler suite without requiring a GPU. No new hosted CI run was triggered.

Vendor references for probe interpretation are [NVIDIA System Management Interface](https://docs.nvidia.com/deploy/nvidia-smi/) and [FFmpeg documentation](https://ffmpeg.org/ffmpeg.html).

Changed files include the CUDA adapter, hardware probe, scheduler, tests, the CI scheduler test step and stage records. No input or output token counts were exposed. To roll back, revert the Stage 05 implementation and handoff commits together. Retain the Stage 04 approval. The diagnostic uses temporary outputs.

Implementation commit af978274541dab2a8f434a72a4f27b3ffcafa1b1 and the tracked secret scan returned exit 0.
