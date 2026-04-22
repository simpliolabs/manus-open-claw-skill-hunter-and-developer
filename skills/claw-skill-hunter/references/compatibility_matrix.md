# Compatibility Matrix: ClawHub Skills to Manus

This document describes what converts cleanly from OpenClaw/ClawHub skills to Manus skills, what needs adaptation, and what is incompatible.

## Automatic Conversions (Handled by transform_skill.py)

| Pattern | ClawHub Original | Manus Equivalent | Severity |
|---------|-----------------|------------------|----------|
| Home directory | `~/.claude/` | `/home/ubuntu/skills/<slug>/` | High |
| Config directory | `~/.config/claude` | `/home/ubuntu/skills/<slug>` | Medium |
| macOS user paths | `/Users/<name>/` | `/home/ubuntu/` | Medium |
| Homebrew install | `brew install <pkg>` | `sudo apt-get install -y <pkg>` | Medium |
| pip install | `pip install <pkg>` | `sudo pip3 install <pkg>` | Medium |
| Claude Desktop ref | `Claude Desktop` | `Manus` | Low |
| Claude Code ref | `Claude Code` | `Manus` | Low |
| Nix shell | `nix-shell ...` | Comment with apt/pip alternative | Medium |

## Fully Compatible (No Changes Needed)

| Feature | Notes |
|---------|-------|
| SKILL.md format | Identical YAML frontmatter + Markdown body |
| YAML frontmatter | `name`, `description` fields work directly |
| Markdown instructions | Fully supported |
| Bash code blocks | Manus sandbox runs Ubuntu 22.04 |
| Python scripts | Python 3.11 pre-installed |
| Node.js scripts | Node.js 22 pre-installed |
| MCP server references | Manus supports MCP natively |
| Environment variables | Manus supports secrets/env vars |
| File I/O operations | Full filesystem access in sandbox |
| Network/HTTP requests | Internet access available |

## Requires Manual Review

| Feature | Issue | Recommended Fix |
|---------|-------|-----------------|
| API key references | Key may not be in Manus secrets | Document required setup |
| Docker commands | Docker not pre-installed | Add `sudo apt-get install docker.io` |
| GUI/Desktop apps | Manus is headless (no display) | Remove or use headless alternatives |
| Cron jobs | No persistent cron in sandbox | Use Manus schedule tool instead |
| Systemd services | Not available in sandbox | Adapt to foreground processes |

## Incompatible (Cannot Convert)

| Feature | Reason |
|---------|--------|
| AppleScript / osascript | macOS-only |
| macOS `open -a` commands | macOS-only |
| Windows PowerShell | Windows-only |
| Binary-only tools (.exe, .dmg) | Platform-specific binaries |
| Xcode / Swift dependencies | macOS development tools |
| iOS/Android device access | Physical device required |

## Scoring Rubric

The `analyze_skill.py` script uses this rubric to compute a compatibility score (0-100):

| Severity | Points Deducted per Occurrence |
|----------|-------------------------------|
| High | -15 |
| Medium | -8 |
| Low | -3 |
| Info | 0 |

Quality checks (9 total) add a bonus of +5 if more than 80% pass, or a penalty of -20 if fewer than 50% pass.
