"""Choose source suites from the entire push/PR diff; unknown scope runs both."""
import os
from pathlib import Path
import re
import subprocess


def classify(paths: list[str] | None) -> dict[str, bool]:
    if paths is None:
        return {"backend": True, "frontend": True}
    shared = any(path.startswith((".github/workflows/", "docs/contracts/"))
                 or path in {"Dockerfile", "mise.toml", "scripts/ci_scope.py"} for path in paths)
    return {"backend": shared or any(path.startswith("backend/") for path in paths),
            "frontend": shared or any(path.startswith("frontend/") for path in paths)}


def main() -> None:
    base = os.environ.get("BASE_SHA", "")
    paths = None
    if os.environ.get("FORCE_FULL") != "true" and re.fullmatch(r"[0-9a-f]{40}", base) and base != "0" * 40:
        result = subprocess.run(["git", "diff", "--name-only", "--no-renames", base, "HEAD"],
                                capture_output=True, text=True)
        if result.returncode == 0:
            paths = result.stdout.splitlines()
    scope = classify(paths)
    output = "".join(f"{name}={str(enabled).lower()}\n" for name, enabled in scope.items())
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as handle:
        handle.write(output)
    print(output, end="")


if __name__ == "__main__":
    main()
