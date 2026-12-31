import importlib.util
import tempfile
import unittest

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

spec = importlib.util.spec_from_file_location(
    "distribution_build",
    ROOT / "distribution/build.py",
)

builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class DistributionHardeningTest(unittest.TestCase):

    def test_reproducible_archive(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)

            paths = [root / "a.gz", root / "b.gz"]

            for path in paths:
                with builder.reproducible_archive(path) as a:
                    builder.add_file(
                        a, "sample.txt", b"sample"
                    )

            self.assertEqual(
                paths[0].read_bytes(),
                paths[1].read_bytes(),
            )

    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "existing.gz"
            path.write_bytes(b"retained")

            with self.assertRaises(FileExistsError):
                with builder.reproducible_archive(path):
                    pass

            self.assertEqual(
                path.read_bytes(), b"retained"
            )


if __name__ == "__main__":
    unittest.main()
