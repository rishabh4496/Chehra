# Stage 10 - Camera calibration and FLAME Open fitting

Status **BLOCKED**. Implementation `d21e0b2` is committed on `stage/10-camera-fitting` in `G:\workspace\Chehra-stage10`. Stage 10 cannot pass its full acceptance gate or advance until `flame-2023-open` is legally cleared, downloaded by the owner, converted safely, and pinned in `registry/models.json`, and held-out real-view reprojection is run on private authorized captures.

- Implemented [0003-coordinates.md](docs/decisions/0003-coordinates.md), [calibration.py](workers/python/calibration.py) (perspective intrinsics/extrinsics, $SO(3)$ bundle adjustment, shared shape + per-view pose/expression, Huber + silhouette losses, outlier rejection, confidence atlas, fail-closed `flame-2023-open` loader), and [test_calibration.py](tests/calibration/test_calibration.py).
- Synthetic known-camera recovery and held-out synthetic reprojection pass (`nme_iod = 0.001805`, held-out `0.000394`, zero NaNs, no mirrored geometry). See [evidence.md](docs/stages/10/evidence.md).


Independent review: **CHANGES REQUIRED** (gate not met, code hardened). See [review.md](docs/stages/10/review.md). Still BLOCKED on the FLAME 2023 Open asset and real-view reprojection.
