import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from release_transfer import select_image
from release_metadata import receipt


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.manifest = {'tag': 'v0.2.0', 'repository': 'ogas1024/anitrace',
            'image': 'ghcr.io/ogas1024/anitrace', 'source_revision': 'a' * 40,
            'digest': 'sha256:' + 'b' * 64, 'platforms': [receipt({'tag': 'v0.2.0'},
            'sha256:' + digit * 64, 'a' * 40, platform) for digit, platform in [('c', 'linux/amd64'), ('d', 'linux/arm64')]]}

    def test_selects_tested_platform_digest_not_mutable_version_tag(self):
        result = select_image(self.manifest, 'ogas1024/anitrace', 'v0.2.0', 'linux/amd64')
        self.assertEqual(result['image'], 'ghcr.io/ogas1024/anitrace@sha256:' + 'c' * 64)
        self.assertEqual(result['local_tag'], 'anitrace:0.2.0-aaaaaaa-amd64')

    def test_accepts_original_repository_casing_in_published_manifests(self):
        self.manifest['repository'] = 'ogas1024/AniTrace'
        result = select_image(self.manifest, 'ogas1024/anitrace', 'v0.2.0', 'linux/amd64')
        self.assertEqual(result['image'], 'ghcr.io/ogas1024/anitrace@sha256:' + 'c' * 64)

    def test_rejects_other_or_malformed_repositories(self):
        for repo in ['other/anitrace', 'ogas1024/other', 'ogas1024/anitrace ', None, 42]:
            with self.subTest(repo=repo), self.assertRaises(ValueError):
                select_image(dict(self.manifest, repository=repo), 'ogas1024/anitrace', 'v0.2.0', 'linux/amd64')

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
                    select_image(value, 'ogas1024/anitrace', 'v0.2.0', 'linux/amd64')

    def test_rejects_invalid_inputs(self):
        for tag, platform in [('v0.2.0\nimage=evil', 'linux/amd64'), ('../../private', 'linux/amd64'), ('v0.2.0', 'linux/arm')]:
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                select_image(self.manifest, 'ogas1024/anitrace', tag, platform)
