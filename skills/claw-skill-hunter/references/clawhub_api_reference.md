# ClawHub API Reference

Base URL: `https://clawhub.ai/api/v1`

## Endpoints

| Endpoint | Method | Description | Rate Limit |
|----------|--------|-------------|------------|
| `/search?q=<query>&limit=<n>` | GET | Vector search (OpenAI embeddings) | 180 req/min |
| `/skills/<slug>` | GET | Full skill metadata and stats | 180 req/min |
| `/skills/<slug>/file?path=SKILL.md&tag=latest` | GET | Fetch raw file content | 180 req/min |
| `/skills?limit=<n>` | GET | List skills (no sort param) | 180 req/min |

## Search Response

```json
{
  "results": [
    {
      "score": 3.67,
      "slug": "skill-name",
      "displayName": "Skill Name",
      "summary": "Short description",
      "version": null,
      "updatedAt": 1772336319902
    }
  ]
}
```

## Skill Detail Response

```json
{
  "skill": {
    "displayName": "Skill Name",
    "summary": "Description",
    "stats": {
      "stars": 3313,
      "downloads": 406390,
      "reviews": 53,
      "installsCurrent": 6000,
      "installsAllTime": 6400
    },
    "tags": { "latest": "3.0.16" }
  },
  "owner": { "handle": "author-name" },
  "latestVersion": {
    "license": "MIT-0",
    "changelog": "..."
  }
}
```

## File Endpoint

Returns raw text content (not JSON). Use the `path` parameter to fetch any file from the skill repository. The `tag` parameter specifies the version (use `latest` for the most recent).

## Authentication

No authentication required for read operations. Anonymous rate limit is 180 requests per minute.

## Curated List Fallback

The `VoltAgent/awesome-openclaw-skills` GitHub repository maintains a curated list of 5,400+ skills organized by category. Used as a fallback when the API is unavailable.
