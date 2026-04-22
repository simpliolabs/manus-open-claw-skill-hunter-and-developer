#!/usr/bin/env python3
"""
Fetch and search OpenClaw skills from ClawHub registry.

Data sources (priority order):
1. ClawHub API (clawhub.ai) — real-time, vector search, 180 req/min anonymous
2. Offline cache — fast, no API calls
3. VoltAgent/awesome-openclaw-skills — curated GitHub list (fallback)

Use --search for semantic search, --list for browsing, --deep-dive for SKILL.md.
"""

import json
import os
import sys
import re
import urllib.request
import urllib.error
import urllib.parse
from pathlib import Path
from datetime import datetime

# Constants
CLAWHUB_API = "https://clawhub.ai/api/v1"
CLAWHUB_SITE = "https://clawhub.ai"
CACHE_FILE = Path(__file__).parent.parent / "references" / "popular_skills_cache.json"

AWESOME_REPO = "VoltAgent/awesome-openclaw-skills"
AWESOME_BRANCH = "main"

# Categories from the awesome list
AWESOME_CATEGORIES = [
    "ai-and-llms", "browser-and-automation", "calendar-and-scheduling",
    "cli-utilities", "coding-agents-and-ides", "communication",
    "data-and-analytics", "devops-and-cloud", "git-and-github",
    "image-and-video-generation", "marketing-and-sales", "media-and-streaming",
    "notes-and-pkm", "pdf-and-documents", "productivity-and-tasks",
    "search-and-research", "security-and-passwords", "self-hosted-and-automation",
    "speech-and-transcription", "web-and-frontend-development",
]


def api_get(endpoint: str, params: dict = None) -> dict | list | None:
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
    except urllib.error.HTTPError as e:
        if e.code == 429:
            print(f"Rate limited by ClawHub API.", file=sys.stderr)
        else:
            print(f"HTTP {e.code}: {e.reason}", file=sys.stderr)
        return None
    except Exception as e:
        print(f"API error: {e}", file=sys.stderr)
        return None


def github_get(endpoint: str) -> dict | list | None:
    """Make a GET request to the GitHub API."""
    url = f"https://api.github.com/{endpoint}"
    req = urllib.request.Request(url)
    req.add_header("User-Agent", "Manus-Claw-Skill-Hunter/1.0")
    req.add_header("Accept", "application/vnd.github.v3+json")
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        req.add_header("Authorization", f"token {token}")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode())
    except Exception as e:
        print(f"GitHub API error: {e}", file=sys.stderr)
        return None


# ── Cache ────────────────────────────────────────────────────────────────

def load_cache() -> dict | None:
    if CACHE_FILE.exists():
        try:
            with open(CACHE_FILE) as f:
                return json.load(f)
        except Exception:
            pass
    return None


def save_cache(data: dict):
    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(CACHE_FILE, "w") as f:
            json.dump(data, f, indent=2)
        print("✓ Cache updated", file=sys.stderr)
    except Exception as e:
        print(f"Warning: cache save failed: {e}", file=sys.stderr)


# ── Search ───────────────────────────────────────────────────────────────

def search_clawhub(query: str, limit: int = 20) -> list:
    """Search ClawHub via vector search API."""
    data = api_get("search", {"q": query, "limit": limit, "nonSuspiciousOnly": "true"})
    if data and "results" in data:
        return data["results"]
    return []


def search_cache(keyword: str, cache: dict) -> list:
    """Search the local cache by keyword."""
    kw = keyword.lower()
    matches = []
    for skill in cache.get("skills", []):
        name = skill.get("displayName", skill.get("slug", "")).lower()
        summary = skill.get("summary", "").lower()
        if kw in name or kw in summary:
            matches.append(skill)
    return matches


# ── Skill Detail ─────────────────────────────────────────────────────────

def get_skill_detail(slug: str) -> dict | None:
    """Fetch full skill details from ClawHub API."""
    return api_get(f"skills/{slug}")


def get_skill_file(slug: str, path: str = "SKILL.md") -> str | None:
    """Fetch a file from a skill (defaults to SKILL.md)."""
    data = api_get(f"skills/{slug}/file", {"path": path, "tag": "latest"})
    if data and isinstance(data, str):
        return data
    # The file endpoint returns raw text, not JSON
    url = f"{CLAWHUB_API}/skills/{slug}/file?path={urllib.parse.quote(path)}&tag=latest"
    req = urllib.request.Request(url)
    req.add_header("User-Agent", "Manus-Claw-Skill-Hunter/1.0")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.read().decode()
    except Exception:
        return None


# ── Trending / Popular ───────────────────────────────────────────────────

def fetch_popular_skills(limit: int = 50) -> list:
    """Fetch popular skills by searching common categories."""
    all_skills = []
    seen_slugs = set()
    queries = [
        "self-improving agent", "GitHub integration", "web search",
        "memory", "coding", "automation", "calendar", "database",
        "API", "productivity", "security", "devops",
    ]
    for q in queries:
        results = search_clawhub(q, limit=10)
        for r in results:
            if r["slug"] not in seen_slugs:
                seen_slugs.add(r["slug"])
                all_skills.append(r)
        if len(all_skills) >= limit:
            break
    return all_skills[:limit]


# ── Awesome List (GitHub fallback) ───────────────────────────────────────

def fetch_awesome_readme() -> str | None:
    """Fetch the README from VoltAgent/awesome-openclaw-skills."""
    import base64
    data = github_get(f"repos/{AWESOME_REPO}/contents/README.md?ref={AWESOME_BRANCH}")
    if data and data.get("encoding") == "base64":
        return base64.b64decode(data["content"]).decode("utf-8")
    return None


def parse_awesome_skills(readme: str) -> list:
    """Parse skill entries from the awesome list README."""
    skills = []
    # Pattern: [Skill Name](https://clawhub.ai/owner/slug) - Description
    pattern = r'\[([^\]]+)\]\((https://clawhub\.ai/[^)]+)\)\s*[-–—:]\s*(.+?)(?=\n|$)'
    for match in re.finditer(pattern, readme, re.MULTILINE):
        name = match.group(1).strip()
        url = match.group(2).strip()
        desc = match.group(3).strip()
        # Extract slug from URL
        parts = url.rstrip("/").split("/")
        slug = parts[-1] if len(parts) >= 2 else name.lower().replace(" ", "-")
        owner = parts[-2] if len(parts) >= 2 else ""
        skills.append({
            "slug": slug,
            "displayName": name,
            "summary": desc[:200],
            "owner": owner,
            "clawhub_url": url,
            "source": "awesome-list",
        })
    return skills


# ── Build Cache ──────────────────────────────────────────────────────────

def build_cache() -> dict:
    """Build a fresh cache from ClawHub API + awesome list."""
    print("Building skill cache from ClawHub API...", file=sys.stderr)
    skills = []
    seen = set()

    # Fetch popular skills via search
    popular = fetch_popular_skills(80)
    for s in popular:
        if s["slug"] not in seen:
            seen.add(s["slug"])
            skills.append({
                "slug": s["slug"],
                "displayName": s.get("displayName", s["slug"]),
                "summary": s.get("summary", ""),
                "version": s.get("version"),
                "updatedAt": s.get("updatedAt"),
                "source": "clawhub-api",
            })
    print(f"  ✓ {len(skills)} skills from ClawHub API", file=sys.stderr)

    # Enrich with detail data for top skills
    for skill in skills[:30]:
        detail = get_skill_detail(skill["slug"])
        if detail and "skill" in detail:
            d = detail["skill"]
            skill["stats"] = d.get("stats", {})
            skill["owner"] = detail.get("owner", {}).get("handle", "")

    # Try awesome list
    readme = fetch_awesome_readme()
    if readme:
        awesome = parse_awesome_skills(readme)
        for s in awesome:
            if s["slug"] not in seen:
                seen.add(s["slug"])
                skills.append(s)
        print(f"  ✓ {len(awesome)} additional from awesome list", file=sys.stderr)

    cache = {
        "updated": datetime.utcnow().isoformat(),
        "total": len(skills),
        "skills": skills,
    }
    save_cache(cache)
    return cache


# ── Formatting ───────────────────────────────────────────────────────────

def fmt_num(n) -> str:
    if n is None:
        return "?"
    if isinstance(n, (int, float)) and n >= 1000:
        return f"{n/1000:.1f}k".replace(".0k", "k")
    return str(n)


def fmt_skill(skill: dict, index: int = 0) -> str:
    """Format a skill for display."""
    name = skill.get("displayName", skill.get("slug", "unknown"))
    slug = skill.get("slug", "")
    summary = skill.get("summary", "No description")[:120]
    owner = skill.get("owner", "")
    stats = skill.get("stats", {})
    stars = stats.get("stars")
    downloads = stats.get("downloads") or stats.get("installsAllTime")

    prefix = f"{index}. " if index else "• "
    lines = [f"{prefix}**{name}** (`{slug}`)"]
    if owner:
        lines[0] += f" by {owner}"
    lines.append(f"  {summary}")

    meta = []
    if stars is not None:
        meta.append(f"⭐{fmt_num(stars)}")
    if downloads is not None:
        meta.append(f"↓{fmt_num(downloads)}")
    if meta:
        lines.append(f"  {' | '.join(meta)}")

    lines.append(f"  🔗 {CLAWHUB_SITE}/{owner}/{slug}" if owner else f"  🔗 {CLAWHUB_SITE}/skills/{slug}")
    lines.append(f"  Install: `openclaw skills install {slug}`")
    return "\n".join(lines)


# ── Main ─────────────────────────────────────────────────────────────────

def main():
    import argparse
    parser = argparse.ArgumentParser(description="Claw Skill Hunter — Search OpenClaw skills on ClawHub")
    parser.add_argument("--search", "-s", help="Search skills by keyword (uses vector search)")
    parser.add_argument("--list", "-l", action="store_true", help="List popular/cached skills")
    parser.add_argument("--deep-dive", "-d", metavar="SLUG", help="Fetch full SKILL.md for a skill")
    parser.add_argument("--detail", metavar="SLUG", help="Fetch skill metadata and stats")
    parser.add_argument("--refresh", "-r", action="store_true", help="Rebuild the local cache from API")
    parser.add_argument("--limit", "-n", type=int, default=15, help="Max results (default: 15)")
    parser.add_argument("--json", "-j", action="store_true", help="Output JSON")
    parser.add_argument("--category", "-c", help="Filter awesome list by category slug")
    args = parser.parse_args()

    # ── Refresh cache ────────────────────────────────────────────────
    if args.refresh:
        cache = build_cache()
        print(f"\n✓ Cache refreshed: {cache['total']} skills cached.")
        return

    # ── Deep dive (fetch SKILL.md) ───────────────────────────────────
    if args.deep_dive:
        slug = args.deep_dive
        print(f"Fetching SKILL.md for '{slug}'...", file=sys.stderr)
        content = get_skill_file(slug)
        if not content:
            print(f"Error: Could not fetch SKILL.md for '{slug}'")
            sys.exit(1)
        detail = get_skill_detail(slug)
        if args.json:
            print(json.dumps({
                "slug": slug,
                "detail": detail,
                "skill_md": content[:5000],
            }, indent=2))
        else:
            print(f"\n{'='*60}")
            if detail and "skill" in detail:
                d = detail["skill"]
                owner = detail.get("owner", {}).get("handle", "")
                stats = d.get("stats", {})
                print(f"  {d.get('displayName', slug)} by {owner}")
                print(f"  ⭐ {fmt_num(stats.get('stars'))} | ↓ {fmt_num(stats.get('downloads'))} | v{d.get('tags', {}).get('latest', '?')}")
                print(f"  🔗 {CLAWHUB_SITE}/{owner}/{slug}")
                print(f"  Install: openclaw skills install {slug}")
            print(f"{'='*60}\n")
            # Print SKILL.md content (truncated)
            if len(content) > 4000:
                print(content[:4000])
                print(f"\n... ({len(content)} chars total, truncated)")
            else:
                print(content)
        return

    # ── Skill detail ─────────────────────────────────────────────────
    if args.detail:
        slug = args.detail
        detail = get_skill_detail(slug)
        if not detail:
            print(f"Error: Could not fetch details for '{slug}'")
            sys.exit(1)
        if args.json:
            print(json.dumps(detail, indent=2))
        else:
            d = detail.get("skill", {})
            owner = detail.get("owner", {}).get("handle", "")
            stats = d.get("stats", {})
            lv = detail.get("latestVersion", {})
            print(f"\n{'='*60}")
            print(f"  {d.get('displayName', slug)}")
            print(f"  by {owner}")
            print(f"  {d.get('summary', 'No description')}")
            print(f"{'─'*60}")
            print(f"  Version: {lv.get('version', '?')} | License: {lv.get('license', '?')}")
            print(f"  ⭐ {fmt_num(stats.get('stars'))} | ↓ {fmt_num(stats.get('downloads'))} | 💬 {stats.get('comments', 0)}")
            print(f"  Installs: {fmt_num(stats.get('installsCurrent'))} current | {fmt_num(stats.get('installsAllTime'))} all-time")
            print(f"  🔗 {CLAWHUB_SITE}/{owner}/{slug}")
            print(f"  Install: openclaw skills install {slug}")
            if lv.get("changelog"):
                print(f"\n  Changelog: {lv['changelog'][:200]}")
            print(f"{'='*60}")
        return

    # ── Search ───────────────────────────────────────────────────────
    if args.search:
        print(f"Searching ClawHub for '{args.search}'...", file=sys.stderr)
        results = search_clawhub(args.search, limit=args.limit)
        using_cache = False

        if not results:
            print("API search returned no results, trying cache...", file=sys.stderr)
            cache = load_cache()
            if cache:
                results = search_cache(args.search, cache)
                using_cache = True

        if args.json:
            print(json.dumps({"using_cache": using_cache, "query": args.search, "results": results}, indent=2))
        else:
            if using_cache:
                print("\nℹ️  Using cached data. Run with --refresh for real-time results.\n")
            print(f"=== ClawHub Skills matching '{args.search}' ({len(results)} found) ===\n")
            for i, skill in enumerate(results, 1):
                # Enrich with detail if from API
                if not using_cache and not skill.get("stats"):
                    detail = get_skill_detail(skill["slug"])
                    if detail and "skill" in detail:
                        skill["stats"] = detail["skill"].get("stats", {})
                        skill["owner"] = detail.get("owner", {}).get("handle", "")
                print(fmt_skill(skill, i))
                print()
            if results:
                print("💡 Use --deep-dive SLUG to read the full SKILL.md")
                print("💡 Use --detail SLUG for stats and metadata")
        return

    # ── List ─────────────────────────────────────────────────────────
    cache = load_cache()
    if not cache or args.list:
        if not cache:
            print("No cache found, building...", file=sys.stderr)
            cache = build_cache()

    if args.json:
        print(json.dumps(cache, indent=2))
    else:
        skills = cache.get("skills", [])
        updated = cache.get("updated", "unknown")
        print(f"\n=== Cached OpenClaw Skills ({len(skills)} total, updated {updated}) ===\n")
        for i, skill in enumerate(skills[:args.limit], 1):
            print(fmt_skill(skill, i))
            print()
        if len(skills) > args.limit:
            print(f"... +{len(skills) - args.limit} more (use --limit to show more)")
        print()
        print("💡 --search KEYWORD  | --deep-dive SLUG | --detail SLUG | --refresh")


if __name__ == "__main__":
    main()
