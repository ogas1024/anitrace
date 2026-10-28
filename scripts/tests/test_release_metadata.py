"""Release boundaries: reject mixed versions, unsafe tags and untested images."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from release_metadata import load_plan, load_receipts, receipt


class ReleaseMetadataTests(unittest.TestCase):
    def setUp(self):
        self.plan = load_plan()
        self.revision = "a" * 40

    def test_current_release_matches_app_schema_and_migration(self):
        self.assertTrue(self.plan["tag"].startswith("v"))

    def test_invalid_or_mismatched_tags_cannot_select_other_files(self):
        for tag in ("../../secrets", "v0.1.0\nmalicious=value", "$(id)", "v999.0.0", "v00.1.0"):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                load_plan(tag)

    def test_missing_duplicate_mixed_source_and_failed_receipts_are_rejected(self):
        rows = [receipt(self.plan, "sha256:" + digit * 64, self.revision, platform)
                for digit, platform in (("1", "linux/amd64"), ("2", "linux/arm64"))]
        invalid = [rows[:1], [rows[0], rows[0]]]
        for key, value in (("source_revision", "b" * 40), ("tag", "v999.0.0"),
                           ("synthetic_container_checks", "failed"), ("digest", "sha256:bad")):
            changed = copy.deepcopy(rows)
            changed[1][key] = value
            invalid.append(changed)
        for candidate in [rows, *invalid]:
            with tempfile.TemporaryDirectory() as directory:
                folder = Path(directory)
                for index, row in enumerate(candidate):
                    (folder / f"{index}.json").write_text(json.dumps(row))
                if candidate == rows:
                    self.assertEqual(load_receipts(folder, self.plan, self.revision), rows)
                else:
                    with self.assertRaises(ValueError):
                        load_receipts(folder, self.plan, self.revision)


if __name__ == "__main__":
    unittest.main()
