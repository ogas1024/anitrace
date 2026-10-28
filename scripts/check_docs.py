# /// script
# requires-python = ">=3.11"
# dependencies = ["jsonschema==4.26.0"]
# ///
"""Read-only checks for documentation links and the portable export contract."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from jsonschema import Draft202012Validator, FormatChecker, ValidationError


ROOT = Path(__file__).resolve().parents[1]


def semantic_check(data: dict) -> None:
    """Checks intentionally outside JSON Schema (cross-record invariants)."""
    work_ids: set[str] = set()
    subject_ids: set[int] = set()
    binding_ids: set[str] = set()
    for work in data["works"]:
        if work["id"] in work_ids or work["bangumi_subject_id"] in subject_ids:
            raise ValueError("Duplicate work or Bangumi identity")
        work_ids.add(work["id"])
        subject_ids.add(work["bangumi_subject_id"])
        for link in (work["resource"]["source_url"], work["metadata"]["image_url"]):
            if link:
                parsed = urlsplit(link)
                if not parsed.hostname or parsed.username is not None or parsed.password is not None:
                    raise ValueError("URL must have a host and no embedded credentials")
        for binding in work["bindings"]:
            if binding["id"] in binding_ids:
                raise ValueError("Duplicate binding identity")
            binding_ids.add(binding["id"])
            start, end = binding["episode_start"], binding["episode_end"]
            if start is not None and end is not None and start > end:
                raise ValueError("Episode range is reversed")


def anchors(path: Path) -> set[str]:
    values: set[str] = set()
    occurrences: dict[str, int] = {}
    for line in prose_lines(path):
        if re.match(r"^#{1,6} ", line):
            text = re.sub(r"^#+\s+", "", line).lower()
            text = re.sub(r"\s+#+\s*$", "", text)
            text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
            text = re.sub(r"[^\w\-\s]", "", text)
            slug = re.sub(r"\s", "-", text)
            suffix = occurrences.get(slug, 0)
            candidate = f"{slug}-{suffix}" if suffix else slug
            while candidate in values:
                suffix += 1
                candidate = f"{slug}-{suffix}"
            values.add(candidate)
            occurrences[slug] = suffix + 1
    return values


def prose_lines(path: Path) -> list[str]:
    """Ignore fenced examples; their headings and links are not document content."""
    lines: list[str] = []
    fence: str | None = None
    for line in path.read_text().splitlines():
        match = re.match(r"^\s{0,3}(`{3,}|~{3,})(.*)$", line)
        if match:
            marker, remainder = match.groups()
            if fence is None:
                fence = marker
            elif marker[0] == fence[0] and len(marker) >= len(fence) and not remainder.strip():
                fence = None
            continue
        if fence is None:
            lines.append(line)
    if fence is not None:
        raise ValueError(f"Unclosed code fence: {path}")
    return lines


def markdown_files() -> list[Path]:
    # Deliberately scoped: do not scan dependencies, runtime data or .recovery.
    files = set(ROOT.glob("*.md"))
    for directory in ("docs", ".github", "deploy"):
        files.update((ROOT / directory).rglob("*.md"))
    return sorted(files)


def local_targets(path: Path) -> list[str]:
    text = "\n".join(prose_lines(path))
    targets = re.findall(r"\[[^\]]*\]\(([^)]+)\)", text)
    targets += re.findall(r"^\s{0,3}\[[^\]]+\]:\s*(\S+)", text, re.MULTILINE)
    return [target for target in targets if not urlsplit(target).scheme]


def check_links() -> int:
    count = 0
    errors: list[str] = []
    for path in markdown_files():
        for target in local_targets(path):
            pathname, _, fragment = unquote(target).partition("#")
            resolved = (path.parent / pathname).resolve() if pathname else path
            if not resolved.is_relative_to(ROOT):
                errors.append(f"Non-portable local link from {path.relative_to(ROOT)}: {target}")
            elif not resolved.exists():
                errors.append(f"Missing link from {path.relative_to(ROOT)}: {target}")
            elif fragment and resolved.suffix == ".md" and fragment not in anchors(resolved):
                errors.append(f"Missing heading from {path.relative_to(ROOT)}: {target}")
            count += 1
    if errors:
        raise ValueError("\n".join(errors))
    return count


def check_inventory() -> int:
    index = ROOT / "docs/README.md"
    linked = {(index.parent / unquote(target).split("#", 1)[0]).resolve()
              for target in local_targets(index)}
    active = {path.resolve() for directory in ("product", "reference", "guides", "maintainers", "decisions")
              for path in (ROOT / "docs" / directory).rglob("*.md")}
    missing = sorted(str(path.relative_to(ROOT)) for path in active - linked)
    if missing:
        raise ValueError("Active documents missing from docs/README.md: " + ", ".join(missing))
    mapping = json.loads((ROOT / "docs/archive/path-map.json").read_text())
    for old, new in mapping.items():
        for name in (old, new):
            if not (ROOT / name).resolve().is_relative_to(ROOT):
                raise ValueError(f"Non-portable migration path: {name}")
        if (ROOT / old).exists() or not (ROOT / new).is_file():
            raise ValueError(f"Invalid documentation migration: {old} -> {new}")
    return len(active)


def main() -> None:
    schema = json.loads((ROOT / "docs/contracts/export-v1.schema.json").read_text())
    example = json.loads((ROOT / "docs/contracts/export-v1.example.json").read_text())
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())

    def validate(data: dict) -> None:
        validator.validate(data)
        semantic_check(data)

    validate(example)
    empty = {**example, "works": []}
    validate(empty)
    removed = copy.deepcopy(example)
    removed["works"][0]["collection"].update(present=False, status=None)
    validate(removed)
    legacy = copy.deepcopy(example)
    legacy["works"][0]["resource"].pop("source_title")
    legacy["works"][0]["resource"].pop("tags")
    validate(legacy)
    corrected = copy.deepcopy(example)
    corrected["works"][0]["resource"]["tags"]["resolution"] = "720p"
    validate(corrected)  # Confirmed values need not agree with the original title.

    invalid: list[tuple[str, dict]] = []

    def case(name: str, mutate) -> None:
        data = copy.deepcopy(example)
        mutate(data)
        invalid.append((name, data))

    case("unknown version", lambda d: d.update(format_version=2))
    case("credential field", lambda d: d.update(token="synthetic-forbidden-field"))
    case("invalid status", lambda d: d["works"][0]["collection"].update(status="done"))
    case("contradictory status", lambda d: d["works"][0]["collection"].update(present=False))
    case("unsafe scheme", lambda d: d["works"][0]["resource"].update(source_url="javascript:void(0)"))
    case("URL credentials", lambda d: d["works"][0]["resource"].update(source_url="https://test:test@example.com/"))
    case("bad UUID", lambda d: d["works"][0].update(id="not-a-uuid"))
    case("movie with season", lambda d: d["works"][0]["bindings"][0].update(kind="movie"))
    case("half range", lambda d: d["works"][0]["bindings"][0].update(episode_end=None))
    case("reversed range", lambda d: d["works"][0]["bindings"][0].update(episode_start=20))
    case("duplicate work", lambda d: d["works"].append(copy.deepcopy(d["works"][0])))
    case("duplicate binding", lambda d: d["works"][0]["bindings"].append(copy.deepcopy(d["works"][0]["bindings"][0])))
    case("unknown tag", lambda d: d["works"][0]["resource"]["tags"].update(surprise="x"))
    case("invalid subtitle type", lambda d: d["works"][0]["resource"]["tags"].update(subtitle_types=["embedded"]))
    case("duplicate tag", lambda d: d["works"][0]["resource"]["tags"].update(audio_codecs=["AAC", "AAC"]))
    case("blank source title", lambda d: d["works"][0]["resource"].update(source_title="  "))
    case("long source title", lambda d: d["works"][0]["resource"].update(source_title="x" * 1001))
    for name, data in invalid:
        try:
            validate(data)
        except (ValueError, ValidationError):
            continue
        raise AssertionError(f"Invalid case accepted: {name}")

    v2_schema = json.loads((ROOT / 'docs/contracts/export-v2.schema.json').read_text())
    v2_example = json.loads((ROOT / 'docs/contracts/export-v2.example.json').read_text())
    Draft202012Validator.check_schema(v2_schema)
    v2_validator = Draft202012Validator(v2_schema, format_checker=FormatChecker())
    v2_validator.validate(v2_example)
    semantic_check(v2_example)
    invalid_v2 = []
    for field, value in [('format_version', 999), ('token', 'forbidden')]:
        invalid_v2.append({**v2_example, field: value})
    missing = copy.deepcopy(v2_example); missing.pop('history'); invalid_v2.append(missing)
    for value in ({'precision': 'unknown', 'value': '2018'},
                  {'precision': 'day', 'value': '2018-02-29', 'timezone': 'UTC'},
                  {'precision': 'exact', 'value': '2018-01-01T00:00:00', 'timezone': 'UTC'}):
        invalid_time = copy.deepcopy(v2_example)
        invalid_time['history']['records'][0]['watch_time'] = value
        invalid_v2.append(invalid_time)
    for data in invalid_v2:
        if v2_validator.is_valid(data):
            raise AssertionError('Invalid v2 machine-contract example accepted')

    links = check_links()
    documents = check_inventory()
    print(f"PASS: schema valid; 5 valid examples; {len(invalid)} invalid cases rejected; {links} local links checked.")
    print(f'PASS: v2 schema/example valid; {len(invalid_v2)} invalid v2 cases rejected. History relational checks run in backend tests.')
    print(f"PASS: {documents} active documents indexed; historical path migration valid.")
    print("Documentation checks only; no application tests or external account calls.")


if __name__ == "__main__":
    main()
