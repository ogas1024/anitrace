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
    for line in path.read_text().splitlines():
        if re.match(r"^#{1,6} ", line):
            text = re.sub(r"^#+\s+", "", line).lower()
            text = re.sub(r"[^\w\-\s]", "", text)
            values.add(re.sub(r"\s", "-", text))
    return values


def check_links() -> int:
    count = 0
    files = [ROOT / "README.md", ROOT / "AGENTS.md", *sorted((ROOT / "docs").glob("*.md"))]
    for path in files:
        text = path.read_text()
        if text.count("```") % 2:
            raise ValueError(f"Unclosed code fence: {path.relative_to(ROOT)}")
        for target in re.findall(r"\[[^\]]*\]\(([^)]+)\)", text):
            if target.startswith(("https://", "http://", "mailto:")):
                continue
            pathname, _, fragment = unquote(target).partition("#")
            resolved = (path.parent / pathname).resolve() if pathname else path
            if not resolved.is_relative_to(ROOT):
                raise ValueError(f"Non-portable local link from {path.name}: {target}")
            if not resolved.exists():
                raise ValueError(f"Missing link from {path.name}: {target}")
            if fragment and resolved.suffix == ".md" and fragment not in anchors(resolved):
                raise ValueError(f"Missing heading from {path.name}: {target}")
            count += 1
    return count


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
    print(f"PASS: schema valid; 5 valid examples; {len(invalid)} invalid cases rejected; {links} local links checked.")
    print(f'PASS: v2 schema/example valid; {len(invalid_v2)} invalid v2 cases rejected. History relational checks run in backend tests.')
    print("Documentation checks only; no application tests or external account calls.")


if __name__ == "__main__":
    main()
