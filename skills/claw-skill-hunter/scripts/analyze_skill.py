#!/usr/bin/env python3
"""
Analyze a ClawHub skill for Manus compatibility.

Fetches the SKILL.md and metadata from ClawHub, then produces a structured
compatibility report: what converts cleanly, what needs manual work, and
an overall readiness score.

Usage:
    python3 analyze_skill.py <slug>
    python3 analyze_skill.py <slug> --json
    python3 analyze_skill.py <slug> --save-report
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
CLAWHUB_SITE = "https://clawhub.ai"
REPORTS_DIR = Path(__file__).parent.parent / "reports"

# ── Patterns that need transformation ────────────────────────────────────

CLAUDE_PATTERNS = {
    "claude_path_home": {
        "pattern": r"~/\.claude/",
        "severity": "high",
        "description": "Claude home directory reference",
        "fix": "Replace with /home/ubuntu/skills/<skill-name>/",
    },
    "claude_path_config": {
        "pattern": r"~/\.config/claude",
        "severity": "medium",
        "description": "Claude config directory",
        "fix": "Remove or adapt to Manus workspace",
    },
    "openclaw_cli": {
        "pattern": r"openclaw\s+(skills|plugins)\s+(install|update|search)",
        "severity": "low",
        "description": "OpenClaw CLI command (informational, not executable in Manus)",
        "fix": "Keep as documentation reference; not directly executable",
    },
    "claude_specific_ref": {
        "pattern": r"\b(Claude|claude)\s+(Code|Desktop|claude\.ai|Anthropic)\b",
        "severity": "low",
        "description": "Claude-specific product reference",
        "fix": "Replace with Manus equivalent or make generic",
    },
    "claw_frontmatter": {
        "pattern": r"^---\s*\n.*?^---\s*$",
        "severity": "info",
        "description": "YAML frontmatter (Manus-compatible, may need field adjustments)",
        "fix": "Verify 'name' and 'description' fields are present",
    },
    "nix_system": {
        "pattern": r"\b(nix-shell|nix-env|nix\s+develop|flake\.nix)\b",
        "severity": "medium",
        "description": "Nix package manager dependency",
        "fix": "Replace with apt/pip equivalents for Manus sandbox (Ubuntu 22.04)",
    },
    "homebrew": {
        "pattern": r"\b(brew\s+install|Homebrew)\b",
        "severity": "medium",
        "description": "Homebrew (macOS) dependency",
        "fix": "Replace with apt install equivalent for Ubuntu",
    },
    "macos_only": {
        "pattern": r"\b(osascript|AppleScript|NSWorkspace|macOS\s+only)\b",
        "severity": "high",
        "description": "macOS-only functionality",
        "fix": "Flag as incompatible; may need complete rewrite or removal",
    },
    "absolute_path_user": {
        "pattern": r"/Users/\w+/",
        "severity": "medium",
        "description": "macOS absolute user path",
        "fix": "Replace with /home/ubuntu/ for Manus sandbox",
    },
    "mcp_server_ref": {
        "pattern": r"\b(MCP|mcp)\s*(server|tool|protocol)\b",
        "severity": "info",
        "description": "MCP server reference (Manus supports MCP)",
        "fix": "Verify MCP server is available in Manus environment",
    },
    "env_var_api_key": {
        "pattern": r"\b[A-Z_]+_API_KEY\b",
        "severity": "medium",
        "description": "API key environment variable reference",
        "fix": "Verify key is available in Manus secrets or document setup requirement",
    },
}

# ── Quality checks ───────────────────────────────────────────────────────

QUALITY_CHECKS = {
    "has_frontmatter": "YAML frontmatter with name and description",
    "has_name_field": "Frontmatter contains 'name' field",
    "has_description_field": "Frontmatter contains 'description' field",
    "has_workflow": "Contains workflow or step-by-step instructions",
    "has_code_blocks": "Contains executable code blocks",
    "reasonable_length": "SKILL.md is between 20 and 500 lines",
    "has_scripts_ref": "References scripts/ directory",
    "has_references_ref": "References references/ directory",
    "no_binary_deps": "No binary-only dependencies detected",
}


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


def analyze_content(content: str, slug: str) -> dict:
    """Analyze SKILL.md content for compatibility issues."""
    lines = content.split("\n")
    issues = []

    # Check each pattern
    for key, info in CLAUDE_PATTERNS.items():
        if key == "claw_frontmatter":
            matches = re.findall(info["pattern"], content, re.MULTILINE | re.DOTALL)
        else:
            matches = re.findall(info["pattern"], content, re.IGNORECASE)
        if matches:
            issues.append({
                "code": key,
                "severity": info["severity"],
                "description": info["description"],
                "fix": info["fix"],
                "occurrences": len(matches),
                "sample": str(matches[0])[:80] if matches else "",
            })

    # Quality checks
    quality = {}
    quality["has_frontmatter"] = content.strip().startswith("---")
    quality["has_name_field"] = bool(re.search(r"^name:", content, re.MULTILINE))
    quality["has_description_field"] = bool(re.search(r"^description:", content, re.MULTILINE))
    quality["has_workflow"] = bool(re.search(r"(workflow|step\s+\d|##\s+\d)", content, re.IGNORECASE))
    quality["has_code_blocks"] = "```" in content
    quality["reasonable_length"] = 20 <= len(lines) <= 500
    quality["has_scripts_ref"] = "scripts/" in content or "script" in content.lower()
    quality["has_references_ref"] = "references/" in content or "reference" in content.lower()
    quality["no_binary_deps"] = not bool(re.search(r"\b(\.exe|\.dmg|\.app|\.deb)\b", content))

    # Compute readiness score (0-100)
    score = 100
    for issue in issues:
        if issue["severity"] == "high":
            score -= 15 * issue["occurrences"]
        elif issue["severity"] == "medium":
            score -= 8 * issue["occurrences"]
        elif issue["severity"] == "low":
            score -= 3 * issue["occurrences"]

    # Quality bonuses/penalties
    quality_passed = sum(1 for v in quality.values() if v)
    quality_total = len(quality)
    quality_ratio = quality_passed / quality_total
    if quality_ratio < 0.5:
        score -= 20
    elif quality_ratio > 0.8:
        score += 5

    score = max(0, min(100, score))

    # Determine readiness level
    if score >= 80:
        readiness = "READY"
        readiness_desc = "Can be converted to Manus with minimal changes"
    elif score >= 50:
        readiness = "ADAPTABLE"
        readiness_desc = "Convertible with moderate manual adjustments"
    elif score >= 25:
        readiness = "PARTIAL"
        readiness_desc = "Significant rework needed; core logic may be reusable"
    else:
        readiness = "INCOMPATIBLE"
        readiness_desc = "Major platform dependencies; consider building from scratch"

    return {
        "slug": slug,
        "analyzed_at": datetime.utcnow().isoformat(),
        "content_lines": len(lines),
        "content_chars": len(content),
        "readiness": readiness,
        "readiness_description": readiness_desc,
        "score": score,
        "issues": issues,
        "quality": quality,
        "quality_summary": f"{quality_passed}/{quality_total} checks passed",
    }


def format_report(report: dict, detail: dict = None) -> str:
    """Format analysis report for human reading."""
    lines = []
    lines.append("=" * 60)
    lines.append(f"  SKILL ANALYSIS: {report['slug']}")
    lines.append("=" * 60)

    if detail and "skill" in detail:
        d = detail["skill"]
        owner = detail.get("owner", {}).get("handle", "")
        stats = d.get("stats", {})
        lines.append(f"  Author: {owner}")
        lines.append(f"  Stars: {stats.get('stars', '?')} | Downloads: {stats.get('downloads', '?')}")
        lines.append(f"  Version: {d.get('tags', {}).get('latest', '?')}")
        lines.append(f"  URL: {CLAWHUB_SITE}/{owner}/{report['slug']}")

    lines.append(f"\n  Content: {report['content_lines']} lines, {report['content_chars']} chars")
    lines.append("-" * 60)

    # Readiness
    emoji = {"READY": "✅", "ADAPTABLE": "🔧", "PARTIAL": "⚠️", "INCOMPATIBLE": "❌"}
    lines.append(f"\n  {emoji.get(report['readiness'], '?')} Readiness: {report['readiness']} (score: {report['score']}/100)")
    lines.append(f"  {report['readiness_description']}")

    # Issues
    if report["issues"]:
        lines.append(f"\n  Issues Found ({len(report['issues'])}):")
        lines.append("-" * 60)
        for issue in sorted(report["issues"], key=lambda x: {"high": 0, "medium": 1, "low": 2, "info": 3}[x["severity"]]):
            sev_icon = {"high": "🔴", "medium": "🟡", "low": "🔵", "info": "ℹ️"}
            lines.append(f"  {sev_icon.get(issue['severity'], '?')} [{issue['severity'].upper()}] {issue['description']}")
            lines.append(f"    Occurrences: {issue['occurrences']}")
            lines.append(f"    Fix: {issue['fix']}")
            if issue.get("sample"):
                lines.append(f"    Sample: {issue['sample']}")
            lines.append("")
    else:
        lines.append("\n  No compatibility issues found!")

    # Quality
    lines.append(f"\n  Quality: {report['quality_summary']}")
    lines.append("-" * 60)
    for check, passed in report["quality"].items():
        icon = "✅" if passed else "❌"
        desc = QUALITY_CHECKS.get(check, check)
        lines.append(f"  {icon} {desc}")

    lines.append("\n" + "=" * 60)

    # Recommendation
    if report["readiness"] == "READY":
        lines.append("  RECOMMENDATION: Run transform_skill.py to convert this skill.")
        lines.append(f"  python3 transform_skill.py {report['slug']}")
    elif report["readiness"] == "ADAPTABLE":
        lines.append("  RECOMMENDATION: Run transform_skill.py with --review flag.")
        lines.append(f"  python3 transform_skill.py {report['slug']} --review")
    elif report["readiness"] == "PARTIAL":
        lines.append("  RECOMMENDATION: Manual review required before conversion.")
        lines.append("  Use --deep-dive in fetch_claw_skills.py to read the full SKILL.md first.")
    else:
        lines.append("  RECOMMENDATION: This skill has major platform dependencies.")
        lines.append("  Consider using it as inspiration to build a native Manus skill.")

    lines.append("=" * 60)
    return "\n".join(lines)


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Analyze a ClawHub skill for Manus compatibility")
    parser.add_argument("slug", help="ClawHub skill slug to analyze")
    parser.add_argument("--json", "-j", action="store_true", help="Output JSON report")
    parser.add_argument("--save-report", "-s", action="store_true", help="Save report to reports/ directory")
    args = parser.parse_args()

    slug = args.slug
    print(f"Analyzing '{slug}'...", file=sys.stderr)

    # Fetch SKILL.md
    content = fetch_skill_file(slug)
    if not content:
        print(f"Error: Could not fetch SKILL.md for '{slug}'", file=sys.stderr)
        sys.exit(1)

    # Fetch metadata
    detail = api_get(f"skills/{slug}")

    # Analyze
    report = analyze_content(content, slug)

    # Add metadata to report
    if detail and "skill" in detail:
        d = detail["skill"]
        report["metadata"] = {
            "displayName": d.get("displayName", slug),
            "owner": detail.get("owner", {}).get("handle", ""),
            "stats": d.get("stats", {}),
            "version": d.get("tags", {}).get("latest", ""),
            "license": detail.get("latestVersion", {}).get("license", ""),
        }

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_report(report, detail))

    # Save report
    if args.save_report:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        report_path = REPORTS_DIR / f"{slug}_analysis.json"
        with open(report_path, "w") as f:
            json.dump(report, f, indent=2)
        print(f"\nReport saved to: {report_path}", file=sys.stderr)

    return report


if __name__ == "__main__":
    main()
