"""Release boundaries: reject mixed versions, unsafe tags and untested images."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.release_metadata import load_plan, load_receipts, receipt, version_selection


class ReleaseMetadataTests(unittest.TestCase):
    def setUp(self):
        self.plan = load_plan(source_check=True)
        self.revision = "a" * 40

    def test_current_source_carries_a_valid_plan(self):
        self.assertTrue(self.plan["tag"].startswith("v"))

    def test_only_source_checks_allow_migrations_after_an_unchanged_tagged_plan(self):
        root = Path(__file__).resolve().parents[2]
        original = (root / '.github/releases' / (self.plan['tag'] + '.json')).read_bytes()
        with patch('scripts.release_metadata.database_head', return_value='new_unreleased_revision'), \
             patch('scripts.release_metadata.subprocess.run') as git:
            with self.assertRaisesRegex(ValueError, 'Database revision mismatch'):
                load_plan()
            git.assert_not_called()
            git.return_value.returncode = 0
            git.return_value.stdout = original
            self.assertEqual(load_plan(source_check=True), self.plan)
            git.return_value.stdout = b'{}'
            with self.assertRaisesRegex(ValueError, 'unchanged tagged plan'):
                load_plan(source_check=True)
            git.return_value.returncode = 1
            git.return_value.stdout = original
            with self.assertRaisesRegex(ValueError, 'unchanged tagged plan'):
                load_plan(source_check=True)

    def test_version_choice_requires_base_reason_and_matching_increment(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '.github/releases').mkdir(parents=True)
            (root / '.github/releases/v0.3.0.json').write_text('{}')
            plan = dict(tag='v0.3.1', base_tag='v0.3.0', change_type='fix', version_reason='Repair missed seasons')
            version_selection(plan, root)
            invalid = [dict(plan,tag='v0.4.0'),dict(plan,base_tag='v0.2.0'),dict(plan,version_reason=''),
                dict(plan,change_type='feature'),dict(plan,base_tag='../../private')]
            invalid += [{k:v for k,v in plan.items() if k != key} for key in ('base_tag','change_type','version_reason')]
            for candidate in invalid:
                with self.subTest(candidate=candidate),self.assertRaises(ValueError):
                    version_selection(candidate,root)
            version_selection(dict(plan,tag='v0.4.0',change_type='feature'),root)
            version_selection(dict(plan,tag='v0.4.0',change_type='breaking'),root)
            (root / '.github/releases/v0.3.0.json').rename(root / '.github/releases/v1.2.3.json')
            version_selection(dict(plan,tag='v2.0.0',base_tag='v1.2.3',change_type='breaking'),root)

    def test_invalid_or_mismatched_tags_cannot_select_other_files(self):
        for tag in ("../../secrets", "v0.1.0\nmalicious=value", "$(id)", "v999.0.0", "v00.1.0"):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                load_plan(tag)

    def test_product_improvements_breaking_data_and_first_stable_release(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = root / '.github/releases'
            inputs.mkdir(parents=True)
            (inputs / 'v0.4.0.json').write_text('{}')
            plan = dict(base_tag='v0.4.0', tag='v0.4.1', change_type='improvement',
                        data_change='additive', version_reason='Sort an existing library view')
            version_selection(plan, root)
            for changes in [dict(tag='v0.5.0'), dict(data_change='breaking'),
                            dict(change_type='stable'), dict(tag='v1.0.0', change_type='feature')]:
                with self.subTest(changes=changes), self.assertRaises(ValueError):
                    version_selection(dict(plan, **changes), root)
            version_selection(dict(plan, tag='v0.5.0', change_type='breaking', data_change='breaking'), root)
            version_selection(dict(plan, tag='v1.0.0', change_type='stable'), root)
            (inputs / 'v1.0.0.json').write_text('{}')
            with self.assertRaises(ValueError):
                version_selection(dict(plan, tag='v2.0.0', base_tag='v1.0.0', change_type='stable'), root)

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
