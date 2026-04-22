#!/usr/bin/env python3
"""
Bundle multiple ClawHub skills into a Manus skill batch.

Searches ClawHub for skills matching a theme, analyzes each for compatibility,
transforms the compatible ones, and packages them into a single installable
batch with a manifest.

Usage:
    python3 batch_builder.py --theme "web scraping"
    python3 batch_builder.py --theme "productivity" --max 5
    python3 batch_builder.py --slugs "skill-a,skill-b,skill-c"
    python3 batch_builder.py --theme "coding" --min-score 70 --output /path/to/batch
"""

import json
import os
import sys
import shutil
from pathlib import Path
from datetime import datetime

# Import sibling modules
SCRIPT_DIR = Path(__file__).parent
sys.path.insert(0, str(SCRIPT_DIR))

from fetch_claw_skills import search_clawhub, get_skill_detail
from analyze_skill import analyze_content, fetch_skill_file, CLAWHUB_API
from transform_skill import apply_transforms, normalize_frontmatter, create_skill_directory

DEFAULT_OUTPUT = Path("/home/ubuntu/skill-batches")
MANIFEST_TEMPLATE = {
    "batch_name": "",
    "description": "",
    "created_at": "",
    "created_by": "claw-skill-hunter/batch_builder.py",
    "version": "1.0.0",
    "theme": "",
    "skills_count": 0,
    "skills": [],
    "stats": {
        "total_searched": 0,
        "total_analyzed": 0,
        "total_compatible": 0,
        "total_converted": 0,
        "total_skipped": 0,
    },
}


def search_and_collect(theme: str, max_results: int = 10) -> list:
    """Search ClawHub for skills matching a theme."""
    print(f"Searching ClawHub for '{theme}'...", file=sys.stderr)
    results = search_clawhub(theme, limit=max_results)
    print(f"  Found {len(results)} results", file=sys.stderr)
    return results


def analyze_candidates(slugs: list) -> list:
    """Analyze a list of skill slugs for Manus compatibility."""
    reports = []
    for i, slug in enumerate(slugs, 1):
        print(f"  Analyzing [{i}/{len(slugs)}] {slug}...", file=sys.stderr)
        content = fetch_skill_file(slug)
        if not content:
            print(f"    ⚠ Could not fetch SKILL.md — skipping", file=sys.stderr)
            reports.append({"slug": slug, "score": 0, "readiness": "FETCH_FAILED", "error": "Could not fetch SKILL.md"})
            continue

        report = analyze_content(content, slug)
        reports.append(report)

        icon = {"READY": "✅", "ADAPTABLE": "🔧", "PARTIAL": "⚠️", "INCOMPATIBLE": "❌"}.get(report["readiness"], "?")
        print(f"    {icon} {report['readiness']} (score: {report['score']}/100)", file=sys.stderr)

    return reports


def transform_and_install(slug: str, output_dir: Path) -> dict | None:
    """Transform a single skill and install it to the output directory."""
    content = fetch_skill_file(slug)
    if not content:
        return None

    # Fetch metadata
    import urllib.request
    import urllib.parse
    url = f"{CLAWHUB_API}/skills/{slug}"
    req = urllib.request.Request(url)
    req.add_header("User-Agent", "Manus-Claw-Skill-Hunter/1.0")
    req.add_header("Accept", "application/json")
    metadata = {}
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            detail = json.loads(resp.read().decode())
            if detail and "skill" in detail:
                d = detail["skill"]
                metadata = {
                    "displayName": d.get("displayName", slug),
                    "summary": d.get("summary", ""),
                    "owner": detail.get("owner", {}).get("handle", ""),
                    "version": d.get("tags", {}).get("latest", ""),
                    "license": detail.get("latestVersion", {}).get("license", ""),
                }
    except Exception:
        pass

    # Transform
    transformed, changes = apply_transforms(content, slug)
    transformed = normalize_frontmatter(transformed, slug, metadata)

    # Create skill directory
    skill_dir = create_skill_directory(slug, transformed, output_dir, metadata)

    return {
        "slug": slug,
        "displayName": metadata.get("displayName", slug),
        "owner": metadata.get("owner", ""),
        "version": metadata.get("version", ""),
        "changes_applied": len(changes),
        "output_dir": str(skill_dir),
    }


def build_batch(
    theme: str = None,
    slugs: list = None,
    max_skills: int = 10,
    min_score: int = 50,
    output_dir: Path = DEFAULT_OUTPUT,
    batch_name: str = None,
) -> dict:
    """Build a complete skill batch."""

    # Determine batch name
    if not batch_name:
        if theme:
            safe_theme = theme.lower().replace(" ", "-").replace("/", "-")[:30]
            batch_name = f"batch-{safe_theme}-{datetime.utcnow().strftime('%Y%m%d')}"
        else:
            batch_name = f"batch-custom-{datetime.utcnow().strftime('%Y%m%d')}"

    batch_dir = output_dir / batch_name
    skills_dir = batch_dir / "skills"
    skills_dir.mkdir(parents=True, exist_ok=True)

    # Initialize manifest
    manifest = dict(MANIFEST_TEMPLATE)
    manifest["batch_name"] = batch_name
    manifest["theme"] = theme or "custom"
    manifest["created_at"] = datetime.utcnow().isoformat()

    # Step 1: Collect candidates
    if slugs:
        candidate_slugs = slugs
        manifest["description"] = f"Custom batch of {len(slugs)} selected skills"
    else:
        results = search_and_collect(theme, max_results=max_skills * 2)
        candidate_slugs = [r["slug"] for r in results]
        manifest["description"] = f"Skills matching theme: {theme}"

    manifest["stats"]["total_searched"] = len(candidate_slugs)

    # Step 2: Analyze candidates
    print(f"\nAnalyzing {len(candidate_slugs)} candidates...", file=sys.stderr)
    reports = analyze_candidates(candidate_slugs)
    manifest["stats"]["total_analyzed"] = len(reports)

    # Step 3: Filter by score
    compatible = [r for r in reports if r.get("score", 0) >= min_score]
    compatible.sort(key=lambda x: x.get("score", 0), reverse=True)
    compatible = compatible[:max_skills]
    manifest["stats"]["total_compatible"] = len(compatible)

    skipped = [r for r in reports if r.get("score", 0) < min_score]
    manifest["stats"]["total_skipped"] = len(skipped)

    if not compatible:
        print(f"\n⚠ No skills met the minimum score of {min_score}.", file=sys.stderr)
        print(f"  Try lowering --min-score or broadening the search theme.", file=sys.stderr)
        # Still save manifest with results
        manifest["skills_count"] = 0
        (batch_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        return manifest

    # Step 4: Transform and install
    print(f"\nTransforming {len(compatible)} compatible skills...", file=sys.stderr)
    installed = []
    for i, report in enumerate(compatible, 1):
        slug = report["slug"]
        print(f"  Converting [{i}/{len(compatible)}] {slug}...", file=sys.stderr)

        result = transform_and_install(slug, skills_dir)
        if result:
            result["analysis_score"] = report.get("score", 0)
            result["readiness"] = report.get("readiness", "UNKNOWN")
            installed.append(result)
            print(f"    ✅ Converted successfully", file=sys.stderr)
        else:
            print(f"    ❌ Conversion failed", file=sys.stderr)

    manifest["skills"] = installed
    manifest["skills_count"] = len(installed)
    manifest["stats"]["total_converted"] = len(installed)

    # Step 5: Write manifest
    (batch_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

    # Step 6: Write install script
    install_script = f"""#!/bin/bash
# Install skill batch: {batch_name}
# Generated by claw-skill-hunter/batch_builder.py
# Theme: {theme or 'custom'}

BATCH_DIR="$(cd "$(dirname "$0")" && pwd)"
TARGET_DIR="${{1:-/home/ubuntu/skills}}"

echo "Installing {len(installed)} skills from batch '{batch_name}'..."
echo "Target: $TARGET_DIR"
echo ""

"""
    for skill in installed:
        slug = skill["slug"]
        install_script += f"""# Install {skill.get('displayName', slug)}
if [ -d "$BATCH_DIR/skills/{slug}" ]; then
    cp -r "$BATCH_DIR/skills/{slug}" "$TARGET_DIR/{slug}"
    echo "  ✅ Installed: {slug}"
else
    echo "  ⚠ Missing: {slug}"
fi

"""
    install_script += f"""
echo ""
echo "Done! {len(installed)} skills installed to $TARGET_DIR"
echo "Skills are ready to use in Manus."
"""
    install_path = batch_dir / "install.sh"
    install_path.write_text(install_script)
    install_path.chmod(0o755)

    # Step 7: Write summary README
    readme = f"""# Skill Batch: {batch_name}

> {manifest['description']}

Generated on {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')} by [Claw Skill Hunter](https://github.com/simpliolabs/manus-open-claw-skill-hunter-and-developer)

## Skills Included ({len(installed)})

| Skill | Author | Score | Readiness | Changes |
|-------|--------|-------|-----------|---------|
"""
    for s in installed:
        readme += f"| {s.get('displayName', s['slug'])} | {s.get('owner', '?')} | {s.get('analysis_score', '?')}/100 | {s.get('readiness', '?')} | {s.get('changes_applied', 0)} |\n"

    readme += f"""
## Installation

```bash
# Option 1: Run the install script
bash install.sh

# Option 2: Copy individual skills
cp -r skills/<skill-name> /home/ubuntu/skills/
```

## Pipeline Stats

| Metric | Count |
|--------|-------|
| Searched | {manifest['stats']['total_searched']} |
| Analyzed | {manifest['stats']['total_analyzed']} |
| Compatible (score >= {min_score}) | {manifest['stats']['total_compatible']} |
| Converted | {manifest['stats']['total_converted']} |
| Skipped | {manifest['stats']['total_skipped']} |

## Skipped Skills

"""
    if skipped:
        for s in skipped:
            readme += f"- **{s['slug']}** — score: {s.get('score', 0)}/100, readiness: {s.get('readiness', 'N/A')}\n"
    else:
        readme += "None — all candidates were compatible!\n"

    readme += f"""
---

*Converted from [ClawHub](https://clawhub.ai) by claw-skill-hunter v1.0.0*
"""
    (batch_dir / "README.md").write_text(readme)

    return manifest


def main():
    import argparse
    parser = argparse.ArgumentParser(
        description="Build a Manus skill batch from ClawHub skills",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python3 batch_builder.py --theme "web scraping"
  python3 batch_builder.py --theme "productivity" --max 5 --min-score 70
  python3 batch_builder.py --slugs "self-improving-agent,web-search,memory-system"
  python3 batch_builder.py --theme "coding" --output /home/ubuntu/my-batches
        """,
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--theme", "-t", help="Search theme for finding skills")
    group.add_argument("--slugs", "-s", help="Comma-separated list of specific skill slugs")
    parser.add_argument("--max", "-m", type=int, default=10, help="Maximum skills to include (default: 10)")
    parser.add_argument("--min-score", type=int, default=50, help="Minimum compatibility score (default: 50)")
    parser.add_argument("--output", "-o", type=Path, default=DEFAULT_OUTPUT, help="Output directory")
    parser.add_argument("--name", "-n", help="Custom batch name")
    parser.add_argument("--json", "-j", action="store_true", help="Output manifest as JSON")
    args = parser.parse_args()

    slugs = None
    if args.slugs:
        slugs = [s.strip() for s in args.slugs.split(",") if s.strip()]

    manifest = build_batch(
        theme=args.theme,
        slugs=slugs,
        max_skills=args.max,
        min_score=args.min_score,
        output_dir=args.output,
        batch_name=args.name,
    )

    if args.json:
        print(json.dumps(manifest, indent=2))
    else:
        batch_dir = args.output / manifest["batch_name"]
        print(f"\n{'='*60}")
        print(f"  BATCH BUILD COMPLETE")
        print(f"{'='*60}")
        print(f"  Name:      {manifest['batch_name']}")
        print(f"  Theme:     {manifest.get('theme', 'custom')}")
        print(f"  Skills:    {manifest['skills_count']} converted")
        print(f"  Location:  {batch_dir}/")
        print(f"  Manifest:  {batch_dir}/manifest.json")
        print(f"  Installer: {batch_dir}/install.sh")
        print(f"{'='*60}")
        print(f"\n  To install all skills:")
        print(f"    bash {batch_dir}/install.sh")
        print(f"\n  To install to a custom location:")
        print(f"    bash {batch_dir}/install.sh /path/to/skills")


if __name__ == "__main__":
    main()
