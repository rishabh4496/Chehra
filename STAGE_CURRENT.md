# Stage 12 - Persistent texture and Gaussian avatar

Status **BLOCKED**. Sol 6.2 High independently approved the evaluator and silhouette fixes with limitations for the synthetic mesh-texture scope. Stage 13 remains gated.

- The generated UV atlas, z-buffered renderer, linear-light fusion, confidence overlays and identity reload are verified on synthetic fixtures. See [evidence](docs/stages/12/evidence.md) for the latest tests and independent review.
- Both local evaluation commands validate subject authorization and decode a verified video snapshot. The texture evaluator takes a fresh private output directory.
- Real-media acceptance needs subject-authorized footage, including a Stage 10–11 rerun. The prior real-media numbers are withdrawn from acceptance evidence.
- The owner authorized isolated Gaussian runtime qualification. Both wheel hashes match their publishers. PyTorch computed correct CPU and CUDA gradients, then exited with Windows access violation `0xC0000005` in both autograd probes. gsplat's CUDA extension failed to build on both installed MSVC toolchains with CUDA 12.1. The Gaussian path stays disabled. The release signing identity remains a Stage 36 blocker.
