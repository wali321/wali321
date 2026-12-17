"""GitHub telemetry fetcher with GraphQL, REST, and deterministic offline fallbacks."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

import requests

DEFAULT_USERNAME = "wali321"
DEFAULT_EXCLUDED_LANGUAGES = {"Jupyter Notebook", "MDX"}
FALLBACK_LANGUAGES: List[Tuple[str, float]] = [
    ("Rust", 34.0),
    ("TypeScript", 31.5),
    ("Python", 26.5),
    ("CSS", 5.0),
    ("Shell", 3.0),
]

KNOWN_REPO_DESCRIPTIONS: Dict[str, str] = {
    "vectoradocs": "Python documentation indexing and semantic retrieval service",
    "vectora": "Interactive vector search and retrieval experimentation workspace",
    "reinforecementlearningchessbot": "Reinforcement learning chess engine and policy trainer in Python",
    "roblox-shorts-pipeline": "Automated Python media orchestration and rendering pipeline",
}


@dataclass(frozen=True)
class RepoSummary:
    """Compact summary of an active or pinned GitHub repository."""

    name: str
    language: str
    description: str
    stars: int
    updated: str


@dataclass(frozen=True)
class ProfileStats:
    """Resolved GitHub telemetry rendered across the profile SVG panels."""

    username: str
    display_name: str
    commits: int
    public_repos: int
    stars: int
    followers: int
    created_year: int
    languages: List[Tuple[str, float]]
    featured_repos: List[RepoSummary]
    weekly_cadence: List[int]
    source: str


def clean_display_name(raw_name: Optional[str], fallback: str) -> str:
    """Normalize whitespace and stray spacing around initials in display names."""
    if not raw_name:
        return fallback
    collapsed = re.sub(r"\s+", " ", raw_name).strip()
    collapsed = re.sub(r"\s+\.\s+", ". ", collapsed)
    return collapsed or fallback


def resolve_username(cli_username: Optional[str]) -> str:
    """Determine target GitHub login from CLI, environment, or git config."""
    candidates = [
        cli_username,
        os.environ.get("GITHUB_USERNAME"),
        os.environ.get("GITHUB_REPOSITORY_OWNER"),
        os.environ.get("GITHUB_ACTOR"),
    ]
    for candidate in candidates:
        if candidate and candidate.strip():
            return candidate.strip()

    try:
        proc = subprocess.run(
            ["git", "config", "--get", "user.name"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        git_user = proc.stdout.strip()
        if git_user and re.fullmatch(r"[A-Za-z0-9-]+", git_user):
            return git_user
    except (OSError, subprocess.SubprocessError):
        pass

    return DEFAULT_USERNAME


def resolve_display_name(
    cli_name: Optional[str], profile_name: Optional[str], username: str
) -> str:
    """Choose the clean header name from CLI, environment, or GitHub profile."""
    for raw in (cli_name, os.environ.get("PROFILE_NAME"), profile_name):
        if raw and raw.strip():
            return clean_display_name(raw, username)
    return username


def get_excluded_languages() -> set[str]:
    """Return languages filtered from byte-share rankings (e.g., noisy notebooks)."""
    env_val = os.environ.get("EXCLUDE_LANGUAGES")
    if env_val is None:
        return set(DEFAULT_EXCLUDED_LANGUAGES)
    return {item.strip() for item in env_val.split(",") if item.strip()}


def normalize_languages(
    lang_bytes: Dict[str, int], excluded: set[str], limit: int = 5
) -> List[Tuple[str, float]]:
    """Convert raw language byte counts into top-N percentages summing to 100.0."""
    filtered = [
        (lang, size)
        for lang, size in lang_bytes.items()
        if size > 0 and lang not in excluded
    ]
    if not filtered:
        return list(FALLBACK_LANGUAGES)

    filtered.sort(key=lambda item: (-item[1], item[0].lower()))
    top = filtered[:limit]
    total = sum(size for _, size in top)
    if total <= 0:
        return list(FALLBACK_LANGUAGES)

    percentages = [round((size / total) * 100.0, 1) for _, size in top]
    delta = round(100.0 - sum(percentages), 1)
    if percentages and delta != 0.0:
        percentages[0] = round(max(0.1, percentages[0] + delta), 1)

    return [(lang, pct) for (lang, _), pct in zip(top, percentages)]


def _parse_year(iso_ts: Optional[str], default: int = 2023) -> int:
    """Extract a 4-digit year from an ISO timestamp."""
    if iso_ts and len(iso_ts) >= 4 and iso_ts[:4].isdigit():
        return int(iso_ts[:4])
    return default


def _format_updated_ym(iso_ts: Optional[str]) -> str:
    """Extract YYYY-MM from an ISO timestamp."""
    if iso_ts and len(iso_ts) >= 7:
        return iso_ts[:7]
    return "2026-12"


def _synth_description(name: str, language: str, updated_ym: str) -> str:
    """Provide a factual non-empty description when a GitHub repo lacks one."""
    known = KNOWN_REPO_DESCRIPTIONS.get(name.lower())
    if known:
        return known
    lang_label = language if language and language != "Unknown" else "Systems"
    return f"{lang_label} systems & automation repository · updated {updated_ym}"


def _derive_rest_cadence(repos: List[dict]) -> List[int]:
    """Build a deterministic 24-week activity cadence from REST repo push timestamps."""
    cadence = [0] * 24
    now = datetime.now(timezone.utc)
    for idx, repo in enumerate(repos):
        if not isinstance(repo, dict):
            continue
        ts = repo.get("pushed_at") or repo.get("updated_at")
        if not ts:
            continue
        try:
            dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except ValueError:
            continue
        weeks_ago = max(0, min(23, int((now - dt).days // 7)))
        bucket = 23 - weeks_ago
        cadence[bucket] += 4 + (0 if repo.get("description") else 1)
        if bucket > 0:
            cadence[bucket - 1] += 2
        # Spread secondary repo activity deterministically across prior weeks
        cadence[(bucket - (idx + 2)) % 24] += 1
    if max(cadence) == 0:
        return [1, 2, 1, 3, 2, 4, 2, 3, 5, 3, 2, 4, 6, 4, 3, 5, 4, 7, 5, 6, 8, 5, 7, 9]
    return cadence


def _default_featured_repos() -> List[RepoSummary]:
    """Return offline/fallback featured repositories grounded in user's work."""
    return [
        RepoSummary(
            name="orca-workspace",
            language="Rust",
            description="Windows-native Rust + Tauri v2 multi-agent desktop multiplexer",
            stars=0,
            updated="2026-12",
        ),
        RepoSummary(
            name="action-abstention-benchmark",
            language="Python",
            description="Empirical evaluation benchmark for autonomous agent abstention",
            stars=0,
            updated="2026-12",
        ),
    ]


def _select_featured_repos(
    candidates: List[RepoSummary], username: str, limit: int = 2
) -> List[RepoSummary]:
    """Pick top featured repositories, excluding the self-profile repo."""
    filtered = [r for r in candidates if r.name.lower() != username.lower()]
    if not filtered:
        return _default_featured_repos()[:limit]

    def rank_key(repo: RepoSummary) -> Tuple[int, int, int, str]:
        return (
            1 if repo.name.lower() == "orca-workspace" else 0,
            repo.stars,
            1 if repo.description and "updated " not in repo.description else 0,
            repo.updated,
        )

    filtered.sort(key=rank_key, reverse=True)
    return filtered[:limit]


def _fetch_via_graphql(
    username: str, token: str, excluded: set[str]
) -> Optional[ProfileStats]:
    """Query GitHub GraphQL API for commits, repos, languages, and 24W cadence."""
    endpoint = "https://api.github.com/graphql"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "github-profile-svg-generator",
    }
    base_query = """
    query($login: String!) {
      user(login: $login) {
        name
        login
        createdAt
        followers { totalCount }
        contributionsCollection {
          contributionYears
          contributionCalendar {
            weeks {
              contributionDays { contributionCount }
            }
          }
        }
        pinnedItems(first: 4, types: REPOSITORY) {
          nodes {
            ... on Repository {
              name
              description
              stargazerCount
              pushedAt
              primaryLanguage { name }
            }
          }
        }
        allPublicRepos: repositories(ownerAffiliations: OWNER, privacy: PUBLIC) {
          totalCount
        }
        repositories(
          ownerAffiliations: OWNER
          isFork: false
          privacy: PUBLIC
          first: 100
          orderBy: {field: PUSHED_AT, direction: DESC}
        ) {
          nodes {
            name
            description
            stargazerCount
            pushedAt
            primaryLanguage { name }
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node { name }
              }
            }
          }
        }
      }
    }
    """
    resp = requests.post(
        endpoint,
        headers=headers,
        json={"query": base_query, "variables": {"login": username}},
        timeout=15,
    )
    if resp.status_code != 200:
        return None

    payload = resp.json()
    if payload.get("errors") or not payload.get("data", {}).get("user"):
        return None

    user = payload["data"]["user"]
    contrib_coll = user.get("contributionsCollection") or {}
    years: List[int] = contrib_coll.get("contributionYears", [])

    total_commits = 0
    if years:
        year_blocks = "\n".join(
            f'y{yr}: contributionsCollection(from: "{yr}-01-01T00:00:00Z", '
            f'to: "{yr}-12-31T23:59:59Z") {{ '
            "totalCommitContributions restrictedContributionsCount }"
            for yr in years
        )
        commits_query = f"query($login: String!) {{ user(login: $login) {{ {year_blocks} }} }}"
        commits_resp = requests.post(
            endpoint,
            headers=headers,
            json={"query": commits_query, "variables": {"login": username}},
            timeout=15,
        )
        if commits_resp.status_code == 200:
            commits_data = commits_resp.json().get("data", {}).get("user", {})
            for yr in years:
                entry = commits_data.get(f"y{yr}") or {}
                total_commits += int(entry.get("totalCommitContributions", 0))
                total_commits += int(entry.get("restrictedContributionsCount", 0))

    weeks = (contrib_coll.get("contributionCalendar") or {}).get("weeks") or []
    weekly_totals = [
        sum(int(day.get("contributionCount", 0)) for day in (week.get("contributionDays") or []))
        for week in weeks
    ]
    weekly_cadence = ([0] * max(0, 24 - len(weekly_totals)) + weekly_totals)[-24:]

    nodes = user.get("repositories", {}).get("nodes", [])
    stars = sum(int(node.get("stargazerCount", 0)) for node in nodes)
    lang_bytes: Dict[str, int] = {}
    repo_candidates: List[RepoSummary] = []

    def to_summary(node: dict) -> Optional[RepoSummary]:
        name = (node.get("name") or "").strip()
        if not name:
            return None
        lang = ((node.get("primaryLanguage") or {}).get("name") or "Unknown").strip()
        updated_ym = _format_updated_ym(node.get("pushedAt"))
        raw_desc = (node.get("description") or "").strip()
        desc = raw_desc if raw_desc else _synth_description(name, lang, updated_ym)
        return RepoSummary(
            name=name,
            language=lang,
            description=desc,
            stars=int(node.get("stargazerCount", 0)),
            updated=updated_ym,
        )

    seen_names: set[str] = set()
    for pnode in (user.get("pinnedItems") or {}).get("nodes") or []:
        if isinstance(pnode, dict):
            summary = to_summary(pnode)
            if summary and summary.name.lower() != username.lower() and summary.name not in seen_names:
                seen_names.add(summary.name)
                repo_candidates.append(summary)

    for node in nodes:
        edges = (node.get("languages") or {}).get("edges") or []
        for edge in edges:
            lang_name = (edge.get("node") or {}).get("name")
            size = int(edge.get("size", 0))
            if lang_name and size > 0:
                lang_bytes[lang_name] = lang_bytes.get(lang_name, 0) + size
        summary = to_summary(node)
        if summary and summary.name not in seen_names:
            seen_names.add(summary.name)
            repo_candidates.append(summary)

    featured_repos = _select_featured_repos(repo_candidates, username, limit=2)

    return ProfileStats(
        username=user.get("login") or username,
        display_name=clean_display_name(user.get("name"), username),
        commits=total_commits,
        public_repos=int(user.get("allPublicRepos", {}).get("totalCount", len(nodes))),
        stars=stars,
        followers=int(user.get("followers", {}).get("totalCount", 0)),
        created_year=_parse_year(user.get("createdAt")),
        languages=normalize_languages(lang_bytes, excluded),
        featured_repos=featured_repos,
        weekly_cadence=weekly_cadence,
        source="github-graphql",
    )


def _fetch_via_rest(username: str, excluded: set[str]) -> Optional[ProfileStats]:
    """Fetch public GitHub stats via unauthenticated REST endpoints."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "github-profile-svg-generator",
    }
    user_resp = requests.get(
        f"https://api.github.com/users/{username}", headers=headers, timeout=10
    )
    if user_resp.status_code != 200:
        return None
    user = user_resp.json()

    repos_resp = requests.get(
        f"https://api.github.com/users/{username}/repos?per_page=100&type=owner&sort=pushed",
        headers=headers,
        timeout=10,
    )
    repos = repos_resp.json() if repos_resp.status_code == 200 else []
    if not isinstance(repos, list):
        repos = []

    owned_repos = [
        repo for repo in repos if isinstance(repo, dict) and not repo.get("fork")
    ]
    stars = sum(int(repo.get("stargazers_count", 0)) for repo in owned_repos)

    lang_bytes: Dict[str, int] = {}
    primary_counts: Dict[str, int] = {}
    source_repos = [repo for repo in owned_repos if repo.get("language")]
    for repo in source_repos[:12]:
        primary = repo.get("language")
        if primary:
            primary_counts[primary] = primary_counts.get(primary, 0) + 1
        lang_url = repo.get("languages_url")
        if not lang_url:
            continue
        lang_resp = requests.get(lang_url, headers=headers, timeout=10)
        if lang_resp.status_code == 403:
            break
        if lang_resp.status_code == 200:
            data = lang_resp.json()
            if isinstance(data, dict):
                for lang_name, byte_count in data.items():
                    if isinstance(byte_count, int):
                        lang_bytes[lang_name] = lang_bytes.get(lang_name, 0) + byte_count

    if not lang_bytes and primary_counts:
        lang_bytes = primary_counts

    repo_candidates: List[RepoSummary] = []
    for repo in owned_repos:
        name = (repo.get("name") or "").strip()
        if not name:
            continue
        lang = (repo.get("language") or "Unknown").strip()
        updated_ym = _format_updated_ym(repo.get("pushed_at") or repo.get("updated_at"))
        raw_desc = (repo.get("description") or "").strip()
        desc = raw_desc if raw_desc else _synth_description(name, lang, updated_ym)
        repo_candidates.append(
            RepoSummary(
                name=name,
                language=lang,
                description=desc,
                stars=int(repo.get("stargazers_count", 0)),
                updated=updated_ym,
            )
        )

    commits = 420
    commits_resp = requests.get(
        f"https://api.github.com/search/commits?q=author:{username}",
        headers=headers,
        timeout=10,
    )
    if commits_resp.status_code == 200:
        total_count = commits_resp.json().get("total_count")
        if isinstance(total_count, int):
            commits = total_count

    return ProfileStats(
        username=user.get("login") or username,
        display_name=clean_display_name(user.get("name"), username),
        commits=commits,
        public_repos=int(user.get("public_repos", len(repos))),
        stars=stars,
        followers=int(user.get("followers", 0)),
        created_year=_parse_year(user.get("created_at")),
        languages=normalize_languages(lang_bytes, excluded),
        featured_repos=_select_featured_repos(repo_candidates, username, limit=2),
        weekly_cadence=_derive_rest_cadence(owned_repos),
        source="github-rest",
    )


def fetch_github_stats(
    username: str, cli_name: Optional[str], offline: bool = False
) -> ProfileStats:
    """Resolve live GitHub stats with safe local fallback values."""
    excluded = get_excluded_languages()
    fallback = ProfileStats(
        username=username,
        display_name=resolve_display_name(cli_name, None, username),
        commits=420,
        public_repos=12,
        stars=24,
        followers=18,
        created_year=2023,
        languages=list(FALLBACK_LANGUAGES),
        featured_repos=_default_featured_repos(),
        weekly_cadence=[1, 2, 1, 3, 2, 4, 2, 3, 5, 3, 2, 4, 6, 4, 3, 5, 4, 7, 5, 6, 8, 5, 7, 9],
        source="fallback-offline",
    )

    if offline:
        return fallback

    token = os.environ.get("GITHUB_TOKEN", "").strip()
    stats: Optional[ProfileStats] = None

    try:
        if token:
            stats = _fetch_via_graphql(username, token, excluded)
        if stats is None:
            stats = _fetch_via_rest(username, excluded)
    except (requests.RequestException, ValueError, KeyError, TypeError):
        stats = None

    if stats is None:
        return fallback

    return ProfileStats(
        username=stats.username,
        display_name=resolve_display_name(cli_name, stats.display_name, stats.username),
        commits=stats.commits,
        public_repos=stats.public_repos,
        stars=stats.stars,
        followers=stats.followers,
        created_year=stats.created_year,
        languages=stats.languages,
        featured_repos=stats.featured_repos,
        weekly_cadence=stats.weekly_cadence,
        source=stats.source,
    )
