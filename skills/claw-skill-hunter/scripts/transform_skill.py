#!/usr/bin/env python3
"""
Transform a ClawHub skill into a Manus-compatible skill.

Downloads the SKILL.md from ClawHub, applies compatibility transformations
(path rewrites, platform-specific removals, structure normalization), and
outputs a ready-to-install Manus skill directory.

Usage:
    python3 transform_skill.py <slug>
    python3 transform_skill.py <slug> --output /path/to/output
    python3 transform_skill.py <slug> --review   # Show diff without writing
    python3 transform_skill.py <slug> --dry-run   # Preview only
"""

import json
import os
import re
import sys
import urllib.request
import urllib.error
import urllib.parse
from pathlib import Path
from datetime import datetime

CLAWHUB_API = "https://clawhub.ai/api/v1"
DEFAULT_OUTPUT = Path("/home/ubuntu/skills")
TEMPLATE_DIR = Path(__file__).parent.parent / "templates" / "converted_skill_template"

# ── Transformation rules ─────────────────────────────────────────────────

TRANSFORMS = [
    # Path rewrites
    {
        "name": "claude_home_to_manus",
        "find": r"~/\.claude/",
        "replace": "/home/ubuntu/skills/{slug}/",
        "flags": 0,
    },
    {
        "name": "claude_config_to_manus",
        "find": r"~/\.config/claude",
        "replace": "/home/ubuntu/skills/{slug}",
        "flags": 0,
    },
    {
        "name": "macos_user_path",
        "find": r"/Users/\w+/",
        "replace": "/home/ubuntu/",
        "flags": 0,
    },
    # Platform references
    {
        "name": "claude_desktop_ref",
        "find": r"\bClaude\s+Desktop\b",
        "replace": "Manus",
        "flags": re.IGNORECASE,
    },
    {
        "name": "claude_code_ref",
        "find": r"\bClaude\s+Code\b",
        "replace": "Manus",
        "flags": re.IGNORECASE,
    },
    # Package manager rewrites
    {
        "name": "brew_to_apt",
        "find": r"brew\s+install\s+(\S+)",
        "replace": r"sudo apt-get install -y \1",
        "flags": 0,
    },
    {
        "name": "pip_to_sudo_pip",
        "find": r"(?<!\bsudo\s)pip3?\s+install\s+",
        "replace": "sudo pip3 install ",
        "flags": 0,
    },
    # Nix to apt (informational comment)
    {
        "name": "nix_shell_note",
        "find": r"nix-shell\s+[^\n]+",
        "replace": "# NOTE: Nix dependency removed — install equivalents via apt/pip",
        "flags": 0,
    },
]

# Lines/sections to strip entirely
STRIP_PATTERNS = [
    r"^\s*osascript\s.*$",  # AppleScript commands
    r"^\s*open\s+-a\s.*$",  # macOS open -a commands
]


def api_get(endpoint: str, params: dict = None):
    """Make a GET request to the ClawHub API."""
    url = f"{CLAWHUB_API}/{endpoint}"
    if params:
        filtered = {k: str(v) for k, v in params.items() if v is not None}
        qs = urllib.parse.urlencode(filtered)
        url = f"{url}?{qs}"
    req = urllib.request.Request(url)
    req.add_header("User-Agent", "Manus-Claw-Skill-Hunter/1.0")
    req.add_header("Accept", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode())
    except Exception as e:
        print(f"API error: {e}", file=sys.stderr)
        return None


def fetch_skill_file(slug: str, path: str = "SKILL.md") -> str | None:
    """Fetch raw file content from a ClawHub skill."""
    url = f"{CLAWHUB_API}/skills/{slug}/file?path={urllib.parse.quote(path)}&tag=latest"
    req = urllib.request.Request(url)
    req.add_header("User-Agent", "Manus-Claw-Skill-Hunter/1.0")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.read().decode()
    except Exception:
        return None


def apply_transforms(content: str, slug: str) -> tuple[str, list]:
    """Apply all transformation rules. Returns (transformed_content, changes_log)."""
    changes = []
    result = content

    for rule in TRANSFORMS:
        pattern = rule["find"].replace("{slug}", slug)
        replacement = rule["replace"].replace("{slug}", slug)
        flags = rule.get("flags", 0)

        matches = re.findall(pattern, result, flags)
        if matches:
            result = re.sub(pattern, replacement, result, flags=flags)
            changes.append({
                "rule": rule["name"],
                "occurrences": len(matches),
                "sample_before": str(matches[0])[:60],
                "replaced_with": replacement[:60],
            })

    # Strip incompatible lines
    lines = result.split("\n")
    stripped = []
    stripped_count = 0
    for line in lines:
        should_strip = False
        for pat in STRIP_PATTERNS:
            if re.match(pat, line, re.IGNORECASE):
                should_strip = True
                break
        if should_strip:
            stripped_count += 1
            stripped.append(f"# REMOVED (platform-incompatible): {line.strip()}")
        else:
            stripped.append(line)

    if stripped_count > 0:
        changes.append({
            "rule": "strip_incompatible_lines",
            "occurrences": stripped_count,
            "sample_before": "(platform-specific commands)",
            "replaced_with": "(commented out)",
        })

    result = "\n".join(stripped)
    return result, changes


def normalize_frontmatter(content: str, slug: str, metadata: dict = None) -> str:
    """Ensure SKILL.md has proper frontmatter for Manus."""
    # Check if frontmatter exists
    if content.strip().startswith("---"):
        # Parse existing frontmatter
        fm_match = re.match(r"^---\s*\n(.*?)\n---\s*\n", content, re.DOTALL)
        if fm_match:
            fm_text = fm_match.group(1)
            body = content[fm_match.end():]

            # Ensure required fields
            if "name:" not in fm_text:
                name = metadata.get("displayName", slug) if metadata else slug
                fm_text = f"name: {name}\n" + fm_text
            if "description:" not in fm_text:
                desc = metadata.get("summary", f"Converted from ClawHub: {slug}") if metadata else f"Converted from ClawHub: {slug}"
                fm_text += f"\ndescription: {desc}"

            # Add provenance
            if "source:" not in fm_text:
                fm_text += f"\nsource: clawhub/{slug}"
            if "converted_at:" not in fm_text:
                fm_text += f"\nconverted_at: {datetime.utcnow().strftime('%Y-%m-%d')}"

            return f"---\n{fm_text}\n---\n{body}"
    else:
        # No frontmatter — add one
        name = metadata.get("displayName", slug) if metadata else slug
        desc = metadata.get("summary", f"Converted from ClawHub: {slug}") if metadata else f"Converted from ClawHub: {slug}"
        fm = f"""---
name: {name}
description: {desc}
source: clawhub/{slug}
converted_at: {datetime.utcnow().strftime('%Y-%m-%d')}
---
"""
        return fm + content

    return content


def create_skill_directory(slug: str, skill_md: str, output_dir: Path, metadata: dict = None) -> Path:
    """Create a complete Manus skill directory."""
    skill_dir = output_dir / slug
    skill_dir.mkdir(parents=True, exist_ok=True)

    # Write SKILL.md
    (skill_dir / "SKILL.md").write_text(skill_md)

    # Create scripts/ directory
    scripts_dir = skill_dir / "scripts"
    scripts_dir.mkdir(exist_ok=True)
    (scripts_dir / ".gitkeep").touch()

    # Create references/ directory
    refs_dir = skill_dir / "references"
    refs_dir.mkdir(exist_ok=True)

    # Write provenance file
    provenance = {
        "source": "clawhub",
        "slug": slug,
        "converted_at": datetime.utcnow().isoformat(),
        "clawhub_url": f"https://clawhub.ai/skills/{slug}",
        "tool": "claw-skill-hunter/transform_skill.py",
        "version": "1.0.0",
    }
    if metadata:
        provenance["original_name"] = metadata.get("displayName", slug)
        provenance["original_owner"] = metadata.get("owner", "")
        provenance["original_version"] = metadata.get("version", "")
        provenance["original_license"] = metadata.get("license", "")

    (refs_dir / "provenance.json").write_text(json.dumps(provenance, indent=2) + "\n")

    return skill_dir


def format_diff(original: str, transformed: str) -> str:
    """Create a simple diff display."""
    orig_lines = original.split("\n")
    trans_lines = transformed.split("\n")

    diff_lines = []
    diff_lines.append("=" * 60)
    diff_lines.append("  TRANSFORMATION PREVIEW")
    diff_lines.append("=" * 60)

    max_lines = max(len(orig_lines), len(trans_lines))
    changes_found = 0

    for i in range(min(max_lines, 200)):  # Cap at 200 lines
        orig = orig_lines[i] if i < len(orig_lines) else ""
        trans = trans_lines[i] if i < len(trans_lines) else ""
        if orig != trans:
            changes_found += 1
            diff_lines.append(f"\n  Line {i+1}:")
            diff_lines.append(f"  - {orig[:100]}")
            diff_lines.append(f"  + {trans[:100]}")

    if changes_found == 0:
        diff_lines.append("\n  No changes needed — skill is already Manus-compatible!")
    else:
        diff_lines.append(f"\n  Total lines changed: {changes_found}")

    diff_lines.append("=" * 60)
    return "\n".join(diff_lines)


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Transform a ClawHub skill for Manus compatibility")
    parser.add_argument("slug", help="ClawHub skill slug to transform")
    parser.add_argument("--output", "-o", type=Path, default=DEFAULT_OUTPUT,
                        help=f"Output directory (default: {DEFAULT_OUTPUT})")
    parser.add_argument("--review", "-r", action="store_true",
                        help="Show diff without writing files")
    parser.add_argument("--dry-run", "-d", action="store_true",
                        help="Preview transformation changes only")
    parser.add_argument("--json", "-j", action="store_true",
                        help="Output transformation log as JSON")
    args = parser.parse_args()

    slug = args.slug
    print(f"Fetching '{slug}' from ClawHub...", file=sys.stderr)

    # Fetch SKILL.md
    content = fetch_skill_file(slug)
    if not content:
        print(f"Error: Could not fetch SKILL.md for '{slug}'", file=sys.stderr)
        sys.exit(1)

    # Fetch metadata
    detail = api_get(f"skills/{slug}")
    metadata = {}
    if detail and "skill" in detail:
        d = detail["skill"]
        metadata = {
            "displayName": d.get("displayName", slug),
            "summary": d.get("summary", ""),
            "owner": detail.get("owner", {}).get("handle", ""),
            "version": d.get("tags", {}).get("latest", ""),
            "license": detail.get("latestVersion", {}).get("license", ""),
        }

    print(f"Transforming...", file=sys.stderr)

    # Apply transformations
    transformed, changes = apply_transforms(content, slug)

    # Normalize frontmatter
    transformed = normalize_frontmatter(transformed, slug, metadata)

    # Build result log
    result = {
        "slug": slug,
        "transformed_at": datetime.utcnow().isoformat(),
        "original_lines": len(content.split("\n")),
        "transformed_lines": len(transformed.split("\n")),
        "changes_applied": len(changes),
        "changes": changes,
        "metadata": metadata,
    }

    if args.dry_run or args.review:
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            print(format_diff(content, transformed))
            print(f"\nChanges applied: {len(changes)}")
            for c in changes:
                print(f"  • {c['rule']}: {c['occurrences']} occurrence(s)")
        return

    # Write skill directory
    skill_dir = create_skill_directory(slug, transformed, args.output, metadata)

    if args.json:
        result["output_dir"] = str(skill_dir)
        print(json.dumps(result, indent=2))
    else:
        print(f"\n✅ Skill converted successfully!")
        print(f"   Output: {skill_dir}/")
        print(f"   Changes: {len(changes)} transformation rules applied")
        print(f"\n   Files created:")
        for f in sorted(skill_dir.rglob("*")):
            if f.is_file():
                rel = f.relative_to(skill_dir)
                print(f"     {rel}")
        print(f"\n   To use in Manus: skill is ready at {skill_dir}/")
        print(f"   To review: cat {skill_dir}/SKILL.md")


if __name__ == "__main__":
    main()
