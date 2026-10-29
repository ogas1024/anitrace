import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from release_transfer import select_image
from release_metadata import receipt


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.manifest = {'tag': 'v0.2.0', 'repository': 'ogas1024/AniTrace',
            'image': 'ghcr.io/ogas1024/anitrace', 'source_revision': 'a' * 40,
            'digest': 'sha256:' + 'b' * 64, 'platforms': [receipt({'tag': 'v0.2.0'},
            'sha256:' + digit * 64, 'a' * 40, platform) for digit, platform in [('c', 'linux/amd64'), ('d', 'linux/arm64')]]}

    def test_selects_tested_platform_digest_not_mutable_version_tag(self):
        result = select_image(self.manifest, 'ogas1024/AniTrace', 'v0.2.0', 'linux/amd64')
        self.assertEqual(result['image'], 'ghcr.io/ogas1024/anitrace@sha256:' + 'c' * 64)
        self.assertEqual(result['local_tag'], 'anitrace:0.2.0-aaaaaaa-amd64')

    def test_rejects_foreign_images_mixed_sources_failed_and_missing_platforms(self):
        for fault in ['image', 'repository', 'revision', 'failed', 'missing', 'duplicate', 'tag']:
            with self.subTest(fault=fault):
                value = copy.deepcopy(self.manifest)
                if fault == 'image': value['image'] = 'ghcr.io/other/private'
                elif fault == 'repository': value['repository'] = 'other/private'
                elif fault == 'revision': value['platforms'][0]['source_revision'] = 'e' * 40
                elif fault == 'failed': value['platforms'][0]['synthetic_container_checks'] = 'failed'
                elif fault == 'missing': value['platforms'].pop()
                elif fault == 'duplicate': value['platforms'][0] = value['platforms'][1]
                else: value['tag'] = 'v0.3.0'
                with self.assertRaises(ValueError):
                    select_image(value, 'ogas1024/AniTrace', 'v0.2.0', 'linux/amd64')

    def test_rejects_invalid_inputs(self):
        for tag, platform in [('v0.2.0\nimage=evil', 'linux/amd64'), ('../../private', 'linux/amd64'), ('v0.2.0', 'linux/arm')]:
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                select_image(self.manifest, 'ogas1024/AniTrace', tag, platform)
