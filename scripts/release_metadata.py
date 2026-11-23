"""Validate local release inputs and bind tested image digests to a source commit.

Standard library only. Never reads service configuration, credentials or databases.
"""
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import re
import subprocess
import tomllib

ROOT = Path(__file__).resolve().parents[1]
TAG = re.compile(r"v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)\Z")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}\Z")
REVISION = re.compile(r"[0-9a-f]{40}\Z")
PLATFORMS = {"linux/amd64", "linux/arm64"}
# Earlier published inputs remain immutable; the explicit selection policy
# begins with the first repair release after v0.3.0.
VERSION_POLICY_SINCE = (0, 3, 1)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def app_version(root: Path) -> str:
    return tomllib.loads((root / "backend/pyproject.toml").read_text())["project"]["version"]


def version_selection(plan: dict, root: Path) -> None:
    current = tuple(map(int, TAG.fullmatch(plan['tag']).groups()))
    if current < VERSION_POLICY_SINCE:
        return
    base = plan.get('base_tag', '')
    require(isinstance(base, str) and TAG.fullmatch(base) is not None, 'Declare the prior release base_tag')
    previous = tuple(map(int, TAG.fullmatch(base).groups()))
    known = [tuple(map(int, TAG.fullmatch(p.stem).groups()))
        for p in (root / '.github/releases').glob('v*.json') if TAG.fullmatch(p.stem) and p.stem != plan['tag']]
    require(bool(known) and previous == max(known), 'base_tag must be the latest previous release input')
    major, minor, patch = previous
    kind = plan.get('change_type')
    if plan.get('data_change') == 'breaking':
        require(kind in {'breaking', 'stable'}, 'Declare incompatible data in the release type')
    if kind in {'fix', 'improvement'}:
        expected = (major, minor, patch + 1)
    elif kind == 'feature':
        expected = (major, minor + 1, 0)
    elif kind == 'breaking':
        expected = (0, minor + 1, 0) if major == 0 else (major + 1, 0, 0)
    elif kind == 'stable' and major == 0:
        expected = (1, 0, 0)
    else:
        raise ValueError('Choose fix, improvement, feature, breaking or the first stable release')
    require(current == expected, 'Version increment must match the declared change_type')
    require(isinstance(plan.get('version_reason'), str) and bool(plan['version_reason'].strip()),
        'Explain why this batch requires the selected version')


def database_head(root: Path, recorded_revision: str | None) -> str:
    revisions, parents = set(), set()
    for path in (root / "backend/migrations/versions").glob("*.py"):
        for node in ast.parse(path.read_text()).body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                name = node.targets[0].id
                if name in {"revision", "down_revision"}:
                    value = ast.literal_eval(node.value)
                    if name == "revision":
                        revisions.add(value)
                    elif value:
                        parents.update(value if isinstance(value, tuple) else (value,))
    heads = revisions - parents
    require(len(heads) == 1, "Release requires one explicit database migration head")
    require(isinstance(recorded_revision, str) and recorded_revision in revisions, "Unknown release database revision")
    return heads.pop()


def load_plan(tag: str | None = None, *, root: Path = ROOT, source_check: bool = False) -> dict:
    version = app_version(root)
    tag = tag or f"v{version}"
    require(isinstance(tag, str) and TAG.fullmatch(tag) is not None, "Tag must be vMAJOR.MINOR.PATCH")
    require(tag == f"v{version}", "Release tag must match backend version")
    plan_path = Path(".github/releases") / f"{tag}.json"
    plan_bytes = (root / plan_path).read_bytes()
    plan = json.loads(plan_bytes)
    require(plan.get("tag") == tag, "Release plan tag mismatch")
    version_selection(plan, root)
    require(plan.get("data_change") in {"none", "additive", "breaking"}, "Declare the data change category")
    for key in ("migration", "rollback"):
        require(isinstance(plan.get(key), str) and bool(plan[key].strip()), f"Missing {key} explanation")
    expected_notes = f".github/releases/{tag}.md"
    require(plan.get("notes") == expected_notes, "Notes must belong to this release")
    require(bool((root / expected_notes).read_text().strip()), "Release notes are empty")
    recorded_revision = plan.get("database_revision")
    if recorded_revision != database_head(root, recorded_revision):
        require(source_check, "Database revision mismatch")
        # Source may have new migrations while still carrying the last shipped
        # version. An untagged or edited candidate must match the current head.
        published = subprocess.run(["git", "show", f"refs/tags/{tag}:{plan_path.as_posix()}"],
                                   cwd=root, capture_output=True)
        require(published.returncode == 0 and published.stdout == plan_bytes,
                "Database revision mismatch; source-only exception requires the unchanged tagged plan")
    schema = json.loads((root / "docs/contracts/export-v2.schema.json").read_text())
    require(plan.get("export_format") == schema["properties"]["format_version"]["const"], "Export format mismatch")
    frontend = json.loads((root / "frontend/package.json").read_text())
    require(frontend["version"] == version, "Frontend version mismatch")
    lock = tomllib.loads((root / "backend/uv.lock").read_text())
    require(next(item["version"] for item in lock["package"] if item["name"] == "anitrace-backend") == version,
            "Backend lockfile version mismatch")
    # These public metadata fields must be updated together on a version bump.
    require(f'version="{version}"' in (root / "backend/app/main.py").read_text(), "OpenAPI version mismatch")
    require(f"'application_version': '{version}'" in (root / "backend/app/services/portability.py").read_text(),
            "Backup application version mismatch")
    return plan


def receipt(plan: dict, digest: str, revision: str, platform: str) -> dict:
    require(DIGEST.fullmatch(digest) is not None, "Invalid image digest")
    require(REVISION.fullmatch(revision) is not None, "Invalid source revision")
    require(platform in PLATFORMS, "Unexpected image platform")
    return {"tag": plan["tag"], "source_revision": revision, "platform": platform,
            "digest": digest, "synthetic_container_checks": "passed"}


def load_receipts(directory: Path, plan: dict, revision: str) -> list[dict]:
    rows = [json.loads(path.read_text()) for path in sorted(directory.glob("*.json"))]
    require(len(rows) == 2, "Exactly two tested platform receipts are required")
    require({row.get("platform") for row in rows} == PLATFORMS, "Missing or duplicate platform")
    for row in rows:
        expected = receipt(plan, row.get("digest", ""), revision, row["platform"])
        require(row == expected, "Receipt source, tag or test result mismatch")
    return rows


def write_new(path: Path, text: str) -> None:
    with path.open("x") as handle:
        handle.write(text)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag")
    parser.add_argument("--source-check", action="store_true",
                        help="Check an unreleased source tree without bumping the last shipped version")
    parser.add_argument("--github-output", type=Path)
    parser.add_argument("--digest", default="")
    parser.add_argument("--revision", default="")
    parser.add_argument("--platform", default="")
    parser.add_argument("--receipt-output", type=Path)
    parser.add_argument("--receipts", type=Path)
    parser.add_argument("--image", default="")
    parser.add_argument("--repository", default="")
    parser.add_argument("--run-url", default="")
    parser.add_argument("--manifest-output", type=Path)
    parser.add_argument("--notes-output", type=Path)
    args = parser.parse_args()
    if args.source_check and any(value for key, value in vars(args).items() if key != 'source_check'):
        parser.error('--source-check is only valid as a standalone source CI check')
    plan = load_plan(args.tag, source_check=args.source_check)
    if args.github_output:
        with args.github_output.open("a") as handle:
            handle.write(f"tag={plan['tag']}\nversion={plan['tag'][1:]}\n")
    if args.receipt_output:
        row = receipt(plan, args.digest, args.revision, args.platform)
        write_new(args.receipt_output, json.dumps(row, indent=2) + "\n")
    rows = load_receipts(args.receipts, plan, args.revision) if args.receipts else []
    if args.manifest_output:
        require(bool(rows), "Manifest requires tested digests")
        require(DIGEST.fullmatch(args.digest) is not None, "Invalid multi-platform digest")
        require(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", args.repository) is not None,
                "Invalid source repository")
        require(args.image == f"ghcr.io/{args.repository.lower()}", "Image must belong to the source repository")
        require(re.fullmatch(rf"https://github\.com/{re.escape(args.repository)}/actions/runs/\d+", args.run_url) is not None,
                "Build run must belong to the source repository")
        manifest = {**plan, "source_revision": args.revision, "repository": args.repository,
                    "image": args.image, "digest": args.digest, "platforms": rows,
                    "build_run": args.run_url, "production_deployment": "not_run"}
        write_new(args.manifest_output, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        require(args.notes_output is not None, "Manifest requires release notes output")
        notes = (ROOT / plan["notes"]).read_text()
        notes += (f"\n## 构建记录\n\n- Commit: `{args.revision}`\n"
                  f"- Image: `{args.image}@{args.digest}`\n- Actions: {args.run_url}\n"
                  f"- 数据变化: `{plan['data_change']}`\n- 迁移: {plan['migration']}\n"
                  f"- 恢复: {plan['rollback']}\n- 双架构合成容器验收通过；生产部署未执行。\n")
        write_new(args.notes_output, notes)
    print(f"PASS: {plan['tag']}; database={plan['database_revision']}; data_change={plan['data_change']}")


if __name__ == "__main__":
    main()
