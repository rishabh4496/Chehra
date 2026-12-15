import unittest
from unittest.mock import patch

from workers.python import hardware


class HardwareTests(unittest.TestCase):
    def test_probe_distinguishes_advertised_and_failed_queries(self):
        replies = [(0, " V....D libx264 H.264\n A..... aac Audio\n"),
                   (1, " V....D h264 ignored\n"),
                   (0, "Hardware acceleration methods:\n cuda\n")]
        with patch.object(hardware, "command", side_effect=replies):
            formats = hardware.codec_capabilities()
        self.assertEqual(formats["encoders"]["advertised"], ["libx264"])
        self.assertEqual(formats["decoders"], {"exit_code": 1, "advertised": []})
        self.assertEqual(formats["hwaccels"]["advertised"], ["cuda"])

    def test_driver_unavailable_runs_cpu_sample(self):
        with patch.object(hardware, "CudaDevice", side_effect=OSError("driver missing")):
            sample = hardware.scheduler_probe()
        self.assertEqual(sample["cuda"]["status"], "unavailable")
        self.assertEqual(sample["downgrade"], "cuda_unavailable")
        self.assertEqual(sample["backend"], "cpu")
        self.assertTrue(sample["sample_verified"])
