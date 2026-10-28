from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from scripts import check_docs


class PortableDocumentationTests(unittest.TestCase):
    def test_nested_docs_and_github_templates_are_checked(self):
        for location in ("docs/guides/nested.md", ".github/PULL_REQUEST_TEMPLATE.md", "deploy/sample/README.md", "CONTRIBUTING.md"):
            with self.subTest(location=location), tempfile.TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                path = root / location
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("[Missing](missing.md)\n")
                with patch.object(check_docs, "ROOT", root), self.assertRaisesRegex(ValueError, "Missing link"):
                    check_docs.check_links()

    def test_fenced_examples_are_not_links_or_headings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            path = root / "README.md"
            path.write_text("# Real\n````md\n# Fake\n[Example](missing.md)\n```\n````\n[Real](#real)\n")
            with patch.object(check_docs, "ROOT", root):
                self.assertEqual(check_docs.anchors(path), {"real"})
                self.assertEqual(check_docs.check_links(), 1)
            path.write_text("~~~md\nUnclosed\n")
            with self.assertRaisesRegex(ValueError, "Unclosed code fence"):
                check_docs.prose_lines(path)

    def test_duplicate_unicode_and_link_headings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "guide.md"
            path.write_text("# 使用方法\n## 使用方法\n## 使用方法\n## [API](api.md) 说明\n")
            self.assertEqual(check_docs.anchors(path), {"使用方法", "使用方法-1", "使用方法-2", "api-说明"})

    def test_reference_links_are_checked(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "README.md").write_text("[Usage][guide]\n[guide]: absent.md\n")
            with patch.object(check_docs, "ROOT", root), self.assertRaisesRegex(ValueError, "Missing link"):
                check_docs.check_links()

    def test_active_inventory_and_migration_targets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "docs/guides").mkdir(parents=True)
            (root / "docs/archive").mkdir()
            (root / "docs/guides/usage.md").write_text("# Usage\n")
            index = root / "docs/README.md"
            index.write_text("# Index\n")
            (root / "docs/archive/path-map.json").write_text(json.dumps({"docs/old.md": "docs/guides/usage.md"}))
            with patch.object(check_docs, "ROOT", root):
                with self.assertRaisesRegex(ValueError, "missing from"):
                    check_docs.check_inventory()
                index.write_text("[Usage](guides/usage.md)\n")
                self.assertEqual(check_docs.check_inventory(), 1)
                (root / "docs/old.md").write_text("# Stale copy\n")
                with self.assertRaisesRegex(ValueError, "Invalid documentation migration"):
                    check_docs.check_inventory()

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
