import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from refresh_tmdb_mapping import render


class TmdbMappingTests(unittest.TestCase):
    def test_only_unique_typed_targets_survive(self):
        values = [('2', 'movie', '3'), ('1', 'tv', '10'), ('1', 'tv', '10'),
                  ('3', 'tv', '9'), ('3', 'movie', '9'), ('4', 'tv', '0')]
        rows = [{'bgm': {'value': bgm}, kind: {'value': identity}} for bgm, kind, identity in values]
        self.assertEqual(render({'results': {'bindings': rows}}), '1\ttv/10\n2\tmovie/3\n')
