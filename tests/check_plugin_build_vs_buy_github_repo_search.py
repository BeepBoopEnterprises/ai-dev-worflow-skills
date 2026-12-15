#!/usr/bin/env python3
"""Validate the build-vs-buy-github-repo-search plugin manifest and its skill.

Checks:
- plugins/build-vs-buy-github-repo-search/.claude-plugin/plugin.json is valid
  JSON (parsed with json.load, not a regex/string check), with "name" ==
  "build-vs-buy-github-repo-search" and a "version" present
- skills/build-vs-buy-github-repo-search/SKILL.md exists and begins with YAML
  frontmatter (delimited by "---" lines) containing "name:" and
  "description:" keys
- that skill directory has a README.md

Exits non-zero with a clear message on any failure; prints a pass line on
success.
"""
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_DIR = REPO_ROOT / "plugins" / "build-vs-buy-github-repo-search"
PLUGIN_MANIFEST_PATH = PLUGIN_DIR / ".claude-plugin" / "plugin.json"
SKILLS_DIR = PLUGIN_DIR / "skills"
SKILL_NAMES = ["build-vs-buy-github-repo-search"]


def fail(message: str) -> None:
    print(f"FAIL: {message}", file=sys.stderr)
    sys.exit(1)


def check_skill_frontmatter(skill_md_path: Path) -> None:
    if not skill_md_path.exists():
        fail(f"skill file not found: {skill_md_path}")

    text = skill_md_path.read_text(encoding="utf-8")
    lines = text.splitlines()

    if not lines or lines[0].strip() != "---":
        fail(f"{skill_md_path} does not start with YAML frontmatter (missing opening '---')")

    try:
        closing_index = lines[1:].index("---") + 1
    except ValueError:
        fail(f"{skill_md_path} frontmatter has no closing '---'")

    frontmatter_lines = lines[1:closing_index]
    frontmatter_text = "\n".join(frontmatter_lines)

    if "name:" not in frontmatter_text:
        fail(f"{skill_md_path} frontmatter missing 'name:' key")

    if "description:" not in frontmatter_text:
        fail(f"{skill_md_path} frontmatter missing 'description:' key")


def main() -> None:
    if not PLUGIN_MANIFEST_PATH.exists():
        fail(f"plugin.json not found at {PLUGIN_MANIFEST_PATH}")

    try:
        with PLUGIN_MANIFEST_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        fail(f"plugin.json is not valid JSON: {e}")

    if data.get("name") != "build-vs-buy-github-repo-search":
        fail(f'expected plugin.json name == "build-vs-buy-github-repo-search", got {data.get("name")!r}')

    if not data.get("version"):
        fail("plugin.json missing a non-empty 'version'")

    for skill_name in SKILL_NAMES:
        skill_dir = SKILLS_DIR / skill_name
        check_skill_frontmatter(skill_dir / "SKILL.md")

        readme = skill_dir / "README.md"
        if not readme.exists():
            fail(f"README.md not found at {readme}")

    print("PASS: plugin.json is valid and the build-vs-buy-github-repo-search skill is present")


if __name__ == "__main__":
    main()
