"""Preview or apply this repository's GitHub settings; never reads credentials.

Uses an already-authenticated gh CLI. No token refresh, paid feature activation,
repository creation, push, release, deployment, deletion or permission expansion.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def api(method: str, endpoint: str, payload: dict | None = None) -> str:
    command = ["gh", "api", "--method", method, endpoint]
    if payload is not None:
        command.extend(["--input", "-"])
    result = subprocess.run(command, input=json.dumps(payload) if payload is not None else None,
                            capture_output=True, text=True)
    if result.returncode:
        # gh errors can mention scopes; no credential value is requested or printed.
        raise RuntimeError(f"{method} {endpoint}: {result.stderr.strip()}")
    return result.stdout


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--required-check", help="Exact observed successful CI check name; enables main ruleset")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", args.repository):
        parser.error("Use owner/repository")
    labels = json.loads((ROOT / ".github/labels.json").read_text())
    settings = {"description": "个人 Bangumi 收藏前端 · 本地观看历史 · 可恢复更新",
                "has_issues": True, "has_wiki": False, "has_discussions": False,
                "has_projects": True, "allow_squash_merge": True, "allow_merge_commit": True,
                "allow_rebase_merge": False, "allow_auto_merge": False,
                "delete_branch_on_merge": True}
    report = {"repository": args.repository, "settings": settings,
              "label_count": len(labels), "default_workflow_permissions": "read",
              "dependabot_alerts_and_security_updates": True,
              "main_required_check": args.required_check, "apply": args.apply,
              "project": "requires separate project permission; no automatic credential changes"}
    if not args.apply:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    prefix = f"repos/{args.repository}"
    repo = json.loads(api("GET", prefix))
    if not repo["private"]:
        raise ValueError("This setup was authorized for a private repository only")
    api("PATCH", prefix, settings)
    for label in labels:
        subprocess.run(["gh", "label", "create", label["name"], "--repo", args.repository,
                        "--color", label["color"], "--description", label["description"], "--force"], check=True)
    api("PUT", f"{prefix}/actions/permissions/workflow",
        {"default_workflow_permissions": "read", "can_approve_pull_request_reviews": False})
    limitations = []
    for endpoint in ("vulnerability-alerts", "automated-security-fixes"):
        try:
            api("PUT", f"{prefix}/{endpoint}")
        except RuntimeError as error:
            limitations.append(str(error))
    if args.required_check:
        ruleset = {"name": "main-maintenance", "target": "branch", "enforcement": "active",
                   "conditions": {"ref_name": {"include": ["refs/heads/main"], "exclude": []}},
                   "rules": [{"type": "deletion"}, {"type": "non_fast_forward"},
                             {"type": "required_status_checks", "parameters": {
                                 "strict_required_status_checks_policy": True,
                                 "required_status_checks": [{"context": args.required_check}]}},
                             {"type": "pull_request", "parameters": {
                                 "required_approving_review_count": 0,
                                 "dismiss_stale_reviews_on_push": False,
                                 "require_code_owner_review": False,
                                 "require_last_push_approval": False,
                                 "required_review_thread_resolution": True}}]}
        try:
            existing = json.loads(api("GET", f"{prefix}/rulesets"))
            match = next((row for row in existing if row["name"] == ruleset["name"]), None)
            if match:
                api("PUT", f"{prefix}/rulesets/{match['id']}", ruleset)
            else:
                api("POST", f"{prefix}/rulesets", ruleset)
        except RuntimeError as error:
            limitations.append(str(error))
    report["limitations"] = limitations
    report["result"] = "partial" if limitations else "applied"
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if limitations:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
