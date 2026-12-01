from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))

from validate_prod_env import effective_values, read_env, validate


class ProductionImageValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        digest = "a" * 64
        self.valid = {
            "API_IMAGE": f"registry.example/api@sha256:{digest}",
            "FRONTEND_IMAGE": f"registry.example/frontend@sha256:{digest}",
        }

    def test_accepts_required_digest_references(self) -> None:
        self.assertEqual(validate(self.valid), [])

    def test_rejects_mutable_tag(self) -> None:
        self.valid["API_IMAGE"] = "registry.example/api:latest"
        self.assertIn("API_IMAGE", " ".join(validate(self.valid)))

    def test_rejects_short_digest(self) -> None:
        self.valid["FRONTEND_IMAGE"] = "registry.example/frontend@sha256:abc123"
        self.assertIn("FRONTEND_IMAGE", " ".join(validate(self.valid)))

    def test_rejects_uppercase_digest(self) -> None:
        self.valid["API_IMAGE"] = "registry.example/api@sha256:" + "A" * 64
        self.assertIn("API_IMAGE", " ".join(validate(self.valid)))

    def test_mock_is_optional_by_default(self) -> None:
        self.assertEqual(validate(self.valid), [])
        self.assertIn("MOCK_FCC_IMAGE", " ".join(validate(self.valid, True)))

    def test_reads_export_and_quoted_values(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory, ".env")
            fixture.write_text(
                'export API_IMAGE="repo/api@sha256:' + "a" * 64 + '"\n',
                encoding="utf-8",
            )
            self.assertTrue(read_env(fixture)["API_IMAGE"].endswith("a" * 64))

    def test_shell_image_override_takes_precedence_and_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory, ".env")
            fixture.write_text(
                "API_IMAGE=repo/api@sha256:"
                + "a" * 64
                + "\nFRONTEND_IMAGE=repo/web@sha256:"
                + "b" * 64
                + "\n",
                encoding="utf-8",
            )
            with patch.dict("os.environ", {"API_IMAGE": "repo/api:latest"}, clear=True):
                errors = validate(effective_values(fixture))
            self.assertIn("API_IMAGE", " ".join(errors))


if __name__ == "__main__":
    unittest.main()
