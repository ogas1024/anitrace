import unittest

from scripts.ci_scope import classify


class CheckScopeTests(unittest.TestCase):
    def test_unknown_or_shared_contract_runs_both_suites(self):
        for paths in (None, [".github/workflows/checks.yml"], ["docs/contracts/export-v2.schema.json"],
                      ["scripts/ci_scope.py"], ["mise.toml"], ["Dockerfile"]):
            self.assertEqual(classify(paths), {"backend": True, "frontend": True})

    def test_docs_only_skips_source_suites(self):
        self.assertEqual(classify(["README.md", "docs/STATUS.md"]), {"backend": False, "frontend": False})

    def test_backend_frontend_and_combined_changes(self):
        self.assertEqual(classify(["backend/app/main.py"]), {"backend": True, "frontend": False})
        self.assertEqual(classify(["frontend/src/main.tsx"]), {"backend": False, "frontend": True})
        self.assertEqual(classify(["frontend/src/main.tsx", "backend/app/main.py"]),
                         {"backend": True, "frontend": True})
