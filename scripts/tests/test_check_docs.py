from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import check_docs


class PortableDocumentationTests(unittest.TestCase):
    def test_existing_file_outside_checkout_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory).resolve()
            root = folder / "repo"
            root.mkdir()
            (root / "docs").mkdir()
            (folder / "outside.md").write_text("# External\n")
            (root / "README.md").write_text("[External](../outside.md)\n")
            (root / "AGENTS.md").write_text("# Rules\n")
            with patch.object(check_docs, "ROOT", root), self.assertRaisesRegex(ValueError, "Non-portable"):
                check_docs.check_links()

    def test_checkout_relative_links_and_anchors_remain_valid(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "docs").mkdir()
            (root / "README.md").write_text("[Guide](docs/guide.md#usage)\n")
            (root / "AGENTS.md").write_text("# Rules\n")
            (root / "docs/guide.md").write_text("# Usage\n")
            with patch.object(check_docs, "ROOT", root):
                self.assertEqual(check_docs.check_links(), 1)
