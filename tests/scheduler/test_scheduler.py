import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from queue import Full
from threading import Event, Thread

from workers.python.scheduler import CudaOutOfMemory, Scheduler, Stage


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.result = self.root / "project.bin"
        self.result.write_bytes(b"original")
        self.trace = []

    def backend(self, name, error=None):
        @contextmanager
        def work():
            self.trace.append("load_" + name)
            try:
                def write(path, checkpoint):
                    checkpoint()
                    path.write_bytes(name.encode())
                    if error:
                        raise error
                yield write
            finally:
                self.trace.append("unload_" + name)
        return work

    def scheduler(self, free=120, capacity=2):
        return Scheduler(capacity, cuda_free_bytes=lambda: free, vram_limit_bytes=100, reserve_bytes=20)

    def test_cuda_oom_retries_cpu_after_unload_and_replaces_atomically(self):
        stage = Stage(self.backend("cpu"), self.backend("cuda", CudaOutOfMemory()), 100)
        scheduler = self.scheduler()
        job = scheduler.submit(stage, self.result)
        self.assertEqual(self.result.read_bytes(), b"original")
        self.assertIs(scheduler.run_next(), job)
        self.assertEqual(job.status, "succeeded")
        self.assertEqual(job.backend, "cpu")
        self.assertEqual(job.downgrade, "cuda_oom")
        self.assertEqual(self.trace, ["load_cuda", "unload_cuda", "load_cpu", "unload_cpu"])
        self.assertEqual(self.result.read_bytes(), b"cpu")
        self.assertEqual(list(self.root.iterdir()), [self.result])

    def test_vram_budget_uses_both_cap_and_free_memory(self):
        for required, free in ((101, 500), (71, 90)):
            with self.subTest(required=required, free=free):
                scheduler = self.scheduler(free=free)
                job = scheduler.submit(Stage(self.backend("cpu"), self.backend("cuda"), required), self.result)
                scheduler.run_next()
                self.assertEqual(job.downgrade, "cuda_budget")
                self.assertEqual(job.backend, "cpu")
        self.assertNotIn("load_cuda", self.trace)

    def test_cuda_selected_when_budget_fits(self):
        scheduler = self.scheduler()
        job = scheduler.submit(Stage(self.backend("cpu"), self.backend("cuda"), 100), self.result)
        scheduler.run_next()
        self.assertEqual((job.status, job.backend, job.downgrade), ("succeeded", "cuda", None))
        self.assertEqual(self.result.read_bytes(), b"cuda")

    def test_bounded_fifo_and_queued_cancel(self):
        scheduler = self.scheduler(capacity=1)
        stage = Stage(self.backend("cpu"))
        job = scheduler.submit(stage, self.result)
        with self.assertRaises(Full):
            scheduler.submit(stage, self.result)
        self.assertTrue(job.cancel())
        self.assertIs(job, scheduler.run_next())
        self.assertEqual(job.status, "cancelled")
        self.assertEqual(self.result.read_bytes(), b"original")
        self.assertEqual(self.trace, [])
        self.assertIsNone(scheduler.run_next())

    def test_inflight_cancel_preserves_project_and_next_job_runs(self):
        started, release = Event(), Event()

        @contextmanager
        def load():
            try:
                def work(path, checkpoint):
                    path.write_bytes(b"partial")
                    started.set()
                    if not release.wait(5):
                        raise TimeoutError
                yield work
            finally:
                self.trace.append("unloaded")

        scheduler = self.scheduler()
        job = scheduler.submit(Stage(load), self.result)
        runner = Thread(target=scheduler.run_next)
        runner.start()
        try:
            self.assertTrue(started.wait(5))
            self.assertTrue(job.cancel())
        finally:
            release.set()
            runner.join(5)
        self.assertFalse(runner.is_alive())
        self.assertEqual(job.status, "cancelled")
        self.assertEqual(self.trace, ["unloaded"])
        self.assertEqual(self.result.read_bytes(), b"original")
        self.assertEqual(list(self.root.iterdir()), [self.result])
        self.assertFalse(job.cancel())
        new_job = scheduler.submit(Stage(self.backend("cpu")), self.result)
        scheduler.run_next()
        self.assertEqual(new_job.status, "succeeded")

    def test_cpu_failure_preserves_existing_project_and_removes_partial(self):
        scheduler = self.scheduler()
        stage = Stage(self.backend("cpu", MemoryError()), self.backend("cuda", CudaOutOfMemory()), 100)
        job = scheduler.submit(stage, self.result)
        scheduler.run_next()
        self.assertEqual((job.status, job.backend, job.downgrade), ("failed", "cpu", "cuda_oom"))
        self.assertEqual(self.result.read_bytes(), b"original")
        self.assertEqual(list(self.root.iterdir()), [self.result])

    def test_unavailable_cuda_downgrades_explicitly(self):
        scheduler = Scheduler(1, vram_limit_bytes=100)
        job = scheduler.submit(Stage(self.backend("cpu"), self.backend("cuda"), 100), self.result)
        scheduler.run_next()
        self.assertEqual((job.status, job.backend, job.downgrade), ("succeeded", "cpu", "cuda_unavailable"))
