"""Programmatic animated SVG profile generator for GitHub username/username repos.

Fetches live GitHub user telemetry via GraphQL (when GITHUB_TOKEN is available)
or public REST APIs, falls back cleanly when offline or rate-limited, and writes
three connected manga-editorial SVG panels into ``assets/``.
"""

from __future__ import annotations

import argparse
import math
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape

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

COMMON_THEME_CSS = """
    :root {
      --bg: #FAF7F0;
      --bg-alt: #F2EDE2;
      --ink: #111811;
      --ink-muted: #525B52;
      --ink-subtle: #C9C3B6;
      --accent: #B91C1C;
      --accent-badge: #B91C1C;
      --on-accent: #FAF7F0;
      --mono: 'JetBrains Mono', 'Fira Code', 'SFMono-Regular', Menlo, Monaco, Consolas, 'Liberation Mono', monospace;
      --sans: -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif;
      --ease-out: cubic-bezier(0.23, 1, 0.32, 1);
    }
    @media (prefers-color-scheme: dark) {
      :root {
        --bg: #111811;
        --bg-alt: #182118;
        --ink: #FAF7F0;
        --ink-muted: #A3ACA3;
        --ink-subtle: #2A342A;
        --accent: #CF2E2E;
        --accent-badge: #B91C1C;
        --on-accent: #FAF7F0;
      }
    }
    .bg-fill { fill: var(--bg); }
    .bg-alt-fill { fill: var(--bg-alt); }
    .ink-fill { fill: var(--ink); }
    .muted-fill { fill: var(--ink-muted); }
    .accent-fill { fill: var(--accent); }
    .accent-badge-fill { fill: var(--accent-badge); }
    .on-accent-fill { fill: var(--on-accent); }
    .bg-stroke { stroke: var(--bg); }
    .ink-stroke { stroke: var(--ink); }
    .muted-stroke { stroke: var(--ink-muted); }
    .subtle-stroke { stroke: var(--ink-subtle); }
    .accent-stroke { stroke: var(--accent); }
"""


@dataclass(frozen=True)
class ProfileStats:
    """Resolved GitHub telemetry rendered across the profile SVG panels."""

    username: str
    display_name: str
    commits: int
    public_repos: int
    stars: int
    followers: int
    languages: List[Tuple[str, float]]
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
    # Keep total strictly at 100.0% by adjusting the largest entry slightly.
    delta = round(100.0 - sum(percentages), 1)
    if percentages and delta != 0.0:
        percentages[0] = round(max(0.1, percentages[0] + delta), 1)

    return [(lang, pct) for (lang, _), pct in zip(top, percentages)]


def _fetch_via_graphql(
    username: str, token: str, excluded: set[str]
) -> Optional[ProfileStats]:
    """Query GitHub GraphQL API for all-time commits, repos, stars, and languages."""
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
        followers { totalCount }
        contributionsCollection { contributionYears }
        allPublicRepos: repositories(ownerAffiliations: OWNER, privacy: PUBLIC) {
          totalCount
        }
        repositories(
          ownerAffiliations: OWNER
          isFork: false
          privacy: PUBLIC
          first: 100
          orderBy: {field: UPDATED_AT, direction: DESC}
        ) {
          nodes {
            stargazerCount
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
    years: List[int] = user.get("contributionsCollection", {}).get(
        "contributionYears", []
    )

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

    nodes = user.get("repositories", {}).get("nodes", [])
    stars = sum(int(node.get("stargazerCount", 0)) for node in nodes)
    lang_bytes: Dict[str, int] = {}
    for node in nodes:
        edges = (node.get("languages") or {}).get("edges") or []
        for edge in edges:
            lang_name = (edge.get("node") or {}).get("name")
            size = int(edge.get("size", 0))
            if lang_name and size > 0:
                lang_bytes[lang_name] = lang_bytes.get(lang_name, 0) + size

    return ProfileStats(
        username=user.get("login") or username,
        display_name=clean_display_name(user.get("name"), username),
        commits=total_commits,
        public_repos=int(user.get("allPublicRepos", {}).get("totalCount", len(nodes))),
        stars=stars,
        followers=int(user.get("followers", {}).get("totalCount", 0)),
        languages=normalize_languages(lang_bytes, excluded),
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

    stars = sum(
        int(repo.get("stargazers_count", 0))
        for repo in repos
        if isinstance(repo, dict) and not repo.get("fork")
    )

    lang_bytes: Dict[str, int] = {}
    primary_counts: Dict[str, int] = {}
    source_repos = [
        repo
        for repo in repos
        if isinstance(repo, dict) and not repo.get("fork") and repo.get("language")
    ]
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
        languages=normalize_languages(lang_bytes, excluded),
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
        languages=list(FALLBACK_LANGUAGES),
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
        languages=stats.languages,
        source=stats.source,
    )


def _hero_football_wireframe(cx: float, cy: float) -> str:
    """Build exact geometric pentagon-hexagon football wireframe SVG lines."""
    pent_r = 14.0
    spoke_r = 29.0
    outer_r = 41.5

    pent_pts: List[Tuple[float, float]] = []
    spoke_pts: List[Tuple[float, float]] = []
    hex_pairs: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []

    for idx in range(5):
        base_deg = -90.0 + 72.0 * idx
        rad = math.radians(base_deg)
        pent_pts.append((cx + pent_r * math.cos(rad), cy + pent_r * math.sin(rad)))
        spoke_pts.append((cx + spoke_r * math.cos(rad), cy + spoke_r * math.sin(rad)))

        rad_a = math.radians(base_deg + 22.0)
        rad_b = math.radians(base_deg + 50.0)
        hex_pairs.append(
            (
                (cx + outer_r * math.cos(rad_a), cy + outer_r * math.sin(rad_a)),
                (cx + outer_r * math.cos(rad_b), cy + outer_r * math.sin(rad_b)),
            )
        )

    pent_attr = " ".join(f"{x:.1f},{y:.1f}" for x, y in pent_pts)
    lines: List[str] = [
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="42" fill="none" stroke="#525B52" stroke-width="1.3" class="muted-stroke" />',
        f'<polygon points="{pent_attr}" fill="none" stroke="#111811" stroke-width="1.5" class="ink-stroke" />',
    ]

    for idx in range(5):
        px, py = pent_pts[idx]
        sx, sy = spoke_pts[idx]
        nx, ny = spoke_pts[(idx + 1) % 5]
        (ax, ay), (bx, by) = hex_pairs[idx]
        lines.append(
            f'<line x1="{px:.1f}" y1="{py:.1f}" x2="{sx:.1f}" y2="{sy:.1f}" '
            'stroke="#111811" stroke-width="1.3" class="ink-stroke" />'
        )
        lines.append(
            f'<polyline points="{sx:.1f},{sy:.1f} {ax:.1f},{ay:.1f} {bx:.1f},{by:.1f} {nx:.1f},{ny:.1f}" '
            'fill="none" stroke="#525B52" stroke-width="1.15" stroke-linejoin="round" class="muted-stroke" />'
        )

    return "\n        ".join(lines)


def render_hero_banner(stats: ProfileStats) -> str:
    """Render Panel 1: Manga masthead hero banner with Zangetsu slash and crest."""
    name_upper = stats.display_name.upper()
    name_len = len(name_upper)
    if name_len <= 12:
        name_size = 40
    elif name_len <= 16:
        name_size = 35
    elif name_len <= 22:
        name_size = 30
    else:
        name_size = 24

    name_esc = escape(name_upper)
    username_esc = escape(stats.username)
    wireframe_svg = _hero_football_wireframe(774.0, 142.0)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 250" width="900" height="250" role="img" aria-label="Profile Hero Banner for {username_esc}">
  <style>{COMMON_THEME_CSS}
    .mono {{
      font-family: var(--mono);
    }}
    .hero-name {{
      font-family: var(--mono);
      font-weight: 800;
      letter-spacing: 0.04em;
    }}
    .cursor {{
      animation: blink 1.1s steps(2, start) infinite;
    }}
    .slash-main {{
      stroke-dasharray: 100;
      stroke-dashoffset: 100;
      animation: slashDraw 0.75s var(--ease-out) 0.1s forwards;
    }}
    .slash-sub {{
      stroke-dasharray: 100;
      stroke-dashoffset: 100;
      animation: slashDraw 0.75s var(--ease-out) 0.22s forwards;
    }}
    .slash-tick {{
      stroke-dasharray: 100;
      stroke-dashoffset: 100;
      animation: slashDraw 0.45s var(--ease-out) 0.35s forwards;
    }}
    .ticker-track {{
      animation: tickerScroll 12s var(--ease-out) infinite;
    }}
    .katana-draw {{
      stroke-dasharray: 100;
      stroke-dashoffset: 100;
      animation: slashDraw 0.8s var(--ease-out) 0.25s forwards;
    }}
    @keyframes blink {{
      0%, 49% {{ opacity: 1; }}
      50%, 100% {{ opacity: 0; }}
    }}
    @keyframes slashDraw {{
      from {{ stroke-dashoffset: 100; }}
      to {{ stroke-dashoffset: 0; }}
    }}
    @keyframes tickerScroll {{
      0%, 19% {{ transform: translateY(0px); }}
      25%, 44% {{ transform: translateY(-28px); }}
      50%, 69% {{ transform: translateY(-56px); }}
      75%, 94% {{ transform: translateY(-84px); }}
      100% {{ transform: translateY(-112px); }}
    }}
    @media (prefers-reduced-motion: reduce) {{
      .cursor, .slash-main, .slash-sub, .slash-tick, .ticker-track, .katana-draw {{
        animation: none;
        stroke-dashoffset: 0;
        transform: none;
        opacity: 1;
      }}
    }}
  </style>

  <defs>
    <pattern id="halftone-hero" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(22)">
      <circle cx="2" cy="2" r="1.1" fill="#111811" class="ink-fill" />
    </pattern>

    <linearGradient id="fade-bl" x1="0" y1="1" x2="1" y2="0">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.18" />
      <stop offset="68%" stop-color="#FFFFFF" stop-opacity="0.04" />
      <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0" />
    </linearGradient>
    <mask id="mask-bl">
      <rect x="2" y="120" width="230" height="128" fill="url(#fade-bl)" />
    </mask>

    <linearGradient id="fade-tr" x1="1" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.18" />
      <stop offset="70%" stop-color="#FFFFFF" stop-opacity="0.04" />
      <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0" />
    </linearGradient>
    <mask id="mask-tr">
      <rect x="720" y="36" width="178" height="145" fill="url(#fade-tr)" />
    </mask>

    <clipPath id="ticker-clip">
      <rect x="118" y="169" width="495" height="26" />
    </clipPath>
  </defs>

  <!-- Base Manga Canvas -->
  <rect x="2" y="2" width="896" height="246" fill="#FAF7F0" stroke="#111811" stroke-width="2" class="bg-fill ink-stroke" />

  <!-- Corner Halftone Shading -->
  <polygon points="3,128 226,247 3,247" fill="url(#halftone-hero)" mask="url(#mask-bl)" />
  <polygon points="728,37 897,37 897,178" fill="url(#halftone-hero)" mask="url(#mask-tr)" />

  <!-- Top Masthead Telemetry Bar -->
  <line x1="2" y1="36" x2="898" y2="36" stroke="#111811" stroke-width="2" class="ink-stroke" />
  <rect x="18" y="16" width="6" height="6" fill="#B91C1C" class="accent-fill" />
  <text x="32" y="22.5" font-size="10.5" font-weight="700" letter-spacing="0.08em" fill="#111811" class="mono ink-fill">ISSUE // 01 · PROFILE.SYS</text>
  <line x1="228" y1="2" x2="228" y2="36" stroke="#111811" stroke-width="1.5" class="ink-stroke" />
  <text x="242" y="22.5" font-size="9.8" font-weight="600" letter-spacing="0.07em" fill="#525B52" class="mono muted-fill">NEXT.JS · TAURI V2 · RUST · PYTHON · FASTAPI · MULTI-AGENT AI</text>
  <text x="880" y="22.5" text-anchor="end" font-size="10.5" font-weight="700" letter-spacing="0.06em" fill="#111811" class="mono ink-fill">@{username_esc}</text>

  <!-- Angled Manga Gutter Separating Masthead and Emblem -->
  <polygon points="658,36 666,36 646,248 638,248" fill="#F2EDE2" class="bg-alt-fill" />
  <line x1="658" y1="36" x2="638" y2="248" stroke="#111811" stroke-width="2" class="ink-stroke" />
  <line x1="666" y1="36" x2="646" y2="248" stroke="#111811" stroke-width="2" class="ink-stroke" />

  <!-- Left / Center Masthead Content -->
  <text x="36" y="74" font-size="12" font-weight="600" letter-spacing="0.06em" class="mono">
    <tspan fill="#B91C1C" class="accent-fill">&gt;_</tspan><tspan dx="8" fill="#525B52" class="muted-fill">whoami --architect</tspan>
  </text>

  <text x="36" y="122" font-size="{name_size}" fill="#111811" class="hero-name ink-fill">{name_esc}<tspan class="cursor accent-fill" fill="#B91C1C" dx="8">&#9610;</tspan></text>

  <!-- Bleach Zangetsu / Reiatsu Animated Ink-Slash Reveal -->
  <path d="M 36 144 C 190 140, 410 142, 596 144" fill="none" stroke="#111811" stroke-width="2.5" stroke-linecap="square" pathLength="100" class="ink-stroke slash-main" />
  <path d="M 36 149 L 470 149" fill="none" stroke="#B91C1C" stroke-width="1.3" pathLength="100" class="accent-stroke slash-sub" />
  <path d="M 550 152 L 560 136" fill="none" stroke="#B91C1C" stroke-width="1.8" pathLength="100" class="accent-stroke slash-tick" />
  <path d="M 560 152 L 570 136" fill="none" stroke="#B91C1C" stroke-width="1.8" pathLength="100" class="accent-stroke slash-tick" />

  <!-- Rotating Subtitle Ticker -->
  <rect x="36" y="170" width="72" height="24" fill="none" stroke="#111811" stroke-width="1.5" class="ink-stroke" />
  <text x="72" y="185.5" text-anchor="middle" font-size="10" font-weight="700" letter-spacing="0.07em" fill="#B91C1C" class="mono accent-fill">SIGNAL</text>
  <g clip-path="url(#ticker-clip)">
    <g transform="translate(120, 186)">
      <g class="ticker-track">
        <text x="0" y="0" font-size="13.5" font-weight="600" letter-spacing="0.04em" fill="#111811" class="mono ink-fill">Code · One Piece · Bleach · Football</text>
        <text x="0" y="28" font-size="13.5" font-weight="600" letter-spacing="0.04em" fill="#111811" class="mono ink-fill">Next.js · Tauri v2 · Rust · Python · FastAPI</text>
        <text x="0" y="56" font-size="13.5" font-weight="600" letter-spacing="0.04em" fill="#111811" class="mono ink-fill">Multi-Agent AI Workflows · Full-Stack Systems</text>
        <text x="0" y="84" font-size="13.5" font-weight="600" letter-spacing="0.04em" fill="#111811" class="mono ink-fill">Grand Line Mindset · Bankai Execution · Tactics &amp; Pace</text>
        <text x="0" y="112" font-size="13.5" font-weight="600" letter-spacing="0.04em" fill="#111811" class="mono ink-fill">Code · One Piece · Bleach · Football</text>
      </g>
    </g>
  </g>

  <text x="36" y="226" font-size="9.5" font-weight="600" letter-spacing="0.07em" fill="#525B52" class="mono muted-fill">[01] SYSTEMS &amp; AI · [02] GRAND LINE · [03] SOUL SOCIETY · [04] PITCH TACTICS</text>

  <!-- Right Chamber Geometric Emblem (Straw Hat + Crossed Katana + Rotating Football Wireframe) -->
  <g aria-label="Geometric Crest Emblem">
    <!-- Outer Compass Ring & Cardinal Ticks -->
    <circle cx="774" cy="142" r="72" fill="none" stroke="#525B52" stroke-width="1" stroke-dasharray="3 5" class="muted-stroke" />
    <line x1="774" y1="64" x2="774" y2="74" stroke="#111811" stroke-width="1.5" class="ink-stroke" />
    <line x1="774" y1="210" x2="774" y2="220" stroke="#111811" stroke-width="1.5" class="ink-stroke" />
    <line x1="696" y1="142" x2="706" y2="142" stroke="#111811" stroke-width="1.5" class="ink-stroke" />
    <line x1="842" y1="142" x2="852" y2="142" stroke="#111811" stroke-width="1.5" class="ink-stroke" />

    <!-- Rotating Football Hex-Pentagon Wireframe -->
    <g>
      <animateTransform attributeName="transform" type="rotate" from="0 774 142" to="360 774 142" dur="42s" repeatCount="indefinite" />
      {wireframe_svg}
    </g>

    <!-- Crossed Katana Slash Lines with Tsuba Handguards -->
    <path d="M 716 191 L 832 93" fill="none" stroke="#111811" stroke-width="2" stroke-linecap="square" pathLength="100" class="ink-stroke katana-draw" />
    <line x1="734" y1="166" x2="744" y2="178" stroke="#111811" stroke-width="2.2" class="ink-stroke" />

    <path d="M 716 93 L 832 191" fill="none" stroke="#B91C1C" stroke-width="2" stroke-linecap="square" pathLength="100" class="accent-stroke katana-draw" />
    <line x1="804" y1="178" x2="814" y2="166" stroke="#B91C1C" stroke-width="2.2" class="accent-stroke" />

    <!-- Stylized Straw Hat Silhouette Arc (with paper knockout halo for crisp intersection) -->
    <path d="M 740 123 A 34 28 0 0 1 808 123" fill="none" stroke="#FAF7F0" stroke-width="5.5" class="bg-stroke" />
    <path d="M 714 124 Q 774 117 834 124" fill="none" stroke="#FAF7F0" stroke-width="5.5" stroke-linecap="round" class="bg-stroke" />
    <path d="M 740 123 A 34 28 0 0 1 808 123" fill="none" stroke="#111811" stroke-width="2.2" class="ink-stroke" />
    <path d="M 741 118 Q 774 114 807 118" fill="none" stroke="#B91C1C" stroke-width="3.6" class="accent-stroke" />
    <path d="M 714 124 Q 774 117 834 124" fill="none" stroke="#111811" stroke-width="2.2" stroke-linecap="round" class="ink-stroke" />

    <text x="774" y="234" text-anchor="middle" font-size="9" font-weight="700" letter-spacing="0.1em" fill="#525B52" class="mono muted-fill">CREST // 04-PILLAR</text>
  </g>
</svg>
"""


def render_stats_panel(stats: ProfileStats) -> str:
    """Render Panel 2: Bounty poster / squad scouting hybrid telemetry card."""
    username_esc = escape(stats.username)
    commits_str = f"{stats.commits:,}"
    repos_str = f"{stats.public_repos:,}"
    stars_str = f"{stats.stars:,}"
    followers_str = f"{stats.followers:,}"

    stat_cards = [
        (22, 84, "COMMITS", "BOUNTY RATING", commits_str, True, 0),
        (236, 84, "PUBLIC REPOS", "DEPLOYED UNITS", repos_str, False, 1),
        (22, 170, "STARS", "ACCLAIM", stars_str, False, 2),
        (236, 170, "FOLLOWERS", "SQUAD / NAKAMA", followers_str, False, 3),
    ]

    cards_svg_parts: List[str] = []
    for x, y, label, sub, val, highlight, idx in stat_cards:
        accent_bar = (
            '<rect x="14" y="10" width="22" height="2.5" fill="#B91C1C" class="accent-fill" />'
            if highlight
            else '<rect x="14" y="10" width="22" height="2.5" fill="#111811" class="ink-fill" />'
        )
        cards_svg_parts.append(
            f"""  <g transform="translate({x}, {y})">
    <g class="stat-enter delay-{idx}">
      <rect x="0" y="0" width="200" height="74" fill="#F2EDE2" stroke="#111811" stroke-width="1.5" class="bg-alt-fill ink-stroke" />
      {accent_bar}
      <text x="14" y="25" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#111811" class="mono ink-fill">{label}</text>
      <text x="186" y="25" text-anchor="end" font-size="8.5" font-weight="600" letter-spacing="0.06em" fill="#525B52" class="mono muted-fill">{sub}</text>
      <text x="14" y="59" font-size="25" font-weight="800" fill="#111811" class="mono num ink-fill">{val}</text>
    </g>
  </g>"""
        )

    lang_rows_parts: List[str] = []
    for idx, (lang_name, pct) in enumerate(stats.languages[:5]):
        row_y = 102 + idx * 30
        bar_y = row_y + 6
        bar_w = max(4.0, (pct / 100.0) * 400.0)
        rank_cls = "accent-fill" if idx == 0 else "muted-fill"
        rank_hex = "#B91C1C" if idx == 0 else "#525B52"
        bar_cls = "accent-fill" if idx == 0 else "ink-fill"
        bar_hex = "#B91C1C" if idx == 0 else "#111811"
        lang_esc = escape(lang_name)

        lang_rows_parts.append(
            f"""  <g>
    <text x="478" y="{row_y}" font-size="10.5" font-weight="700" letter-spacing="0.05em" fill="{rank_hex}" class="mono {rank_cls}">0{idx + 1}</text>
    <text x="502" y="{row_y}" font-size="11" font-weight="700" letter-spacing="0.03em" fill="#111811" class="mono ink-fill">{lang_esc}</text>
    <text x="878" y="{row_y}" text-anchor="end" font-size="10.5" font-weight="700" fill="#111811" class="mono num ink-fill">{pct:.1f}%</text>
    <rect x="478" y="{bar_y}" width="400" height="8" fill="#F2EDE2" stroke="#C9C3B6" stroke-width="1" class="bg-alt-fill subtle-stroke" />
    <rect x="478" y="{bar_y}" width="400" height="8" fill="url(#halftone-stats)" opacity="0.12" />
    <g transform="translate(478, {bar_y})">
      <rect x="0" y="0" width="{bar_w:.1f}" height="8" fill="{bar_hex}" class="{bar_cls} bar-anim delay-{idx}" />
    </g>
  </g>"""
        )

    cards_svg = "\n".join(cards_svg_parts)
    langs_svg = "\n".join(lang_rows_parts)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 290" width="900" height="290" role="img" aria-label="GitHub Stats and Bounty Card for {username_esc}">
  <style>{COMMON_THEME_CSS}
    .mono {{
      font-family: var(--mono);
    }}
    .num {{
      font-variant-numeric: tabular-nums;
    }}
    .stat-enter {{
      opacity: 0;
      transform: translateY(6px);
      animation: fadeSlide 0.45s var(--ease-out) both;
    }}
    .bar-anim {{
      transform-box: fill-box;
      transform-origin: 0 0;
      transform: scaleX(0);
      animation: barDraw 0.85s var(--ease-out) both;
    }}
    .delay-0 {{ animation-delay: 0ms; }}
    .delay-1 {{ animation-delay: 75ms; }}
    .delay-2 {{ animation-delay: 150ms; }}
    .delay-3 {{ animation-delay: 225ms; }}
    .delay-4 {{ animation-delay: 300ms; }}
    @keyframes fadeSlide {{
      from {{ opacity: 0; transform: translateY(6px); }}
      to {{ opacity: 1; transform: translateY(0); }}
    }}
    @keyframes barDraw {{
      from {{ transform: scaleX(0); }}
      to {{ transform: scaleX(1); }}
    }}
    @media (prefers-reduced-motion: reduce) {{
      .stat-enter, .bar-anim {{
        animation: none;
        opacity: 1;
        transform: none;
      }}
    }}
  </style>

  <defs>
    <pattern id="halftone-stats" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(22)">
      <circle cx="2" cy="2" r="1" fill="#111811" class="ink-fill" />
    </pattern>
  </defs>

  <!-- Outer Frame & Corner Registration Marks -->
  <rect x="2" y="2" width="896" height="286" fill="#FAF7F0" stroke="#111811" stroke-width="2" class="bg-fill ink-stroke" />
  <rect x="2" y="2" width="896" height="44" fill="url(#halftone-stats)" opacity="0.06" />

  <!-- Bounty-Style Header Bar -->
  <line x1="2" y1="46" x2="898" y2="46" stroke="#111811" stroke-width="2" class="ink-stroke" />
  <rect x="16" y="13" width="98" height="22" fill="#B91C1C" class="accent-badge-fill" />
  <text x="65" y="27.5" text-anchor="middle" font-size="10" font-weight="800" letter-spacing="0.09em" fill="#FAF7F0" class="mono on-accent-fill">BOUNTY // XI</text>
  <text x="128" y="28.5" font-size="13.5" font-weight="800" letter-spacing="0.06em" fill="#111811" class="mono num ink-fill">ACTIVE DEVELOPER · BOUNTY: {commits_str} COMMITS</text>
  <circle cx="766" cy="24" r="3.5" fill="#B91C1C" class="accent-fill" />
  <text x="878" y="27.5" text-anchor="end" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#525B52" class="mono muted-fill">DOSSIER // LIVE</text>

  <!-- Left Half: Scouting Telemetry Grid -->
  <text x="22" y="71" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#525B52" class="mono muted-fill">01 // SCOUTING TELEMETRY</text>
  <text x="436" y="71" text-anchor="end" font-size="10" font-weight="600" letter-spacing="0.06em" fill="#525B52" class="mono muted-fill">@{username_esc}</text>
{cards_svg}

  <!-- Vertical Spine Divider -->
  <line x1="456" y1="46" x2="456" y2="252" stroke="#111811" stroke-width="2" class="ink-stroke" />

  <!-- Right Half: Top Languages Ink Progress Bars -->
  <text x="478" y="71" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#525B52" class="mono muted-fill">02 // TOP LANGUAGES</text>
  <text x="878" y="71" text-anchor="end" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#525B52" class="mono muted-fill">SHARE</text>
{langs_svg}

  <!-- Footer Strip -->
  <line x1="2" y1="252" x2="898" y2="252" stroke="#111811" stroke-width="2" class="ink-stroke" />
  <text x="22" y="274" font-size="9.5" font-weight="600" letter-spacing="0.06em" fill="#525B52" class="mono muted-fill">STACK // NEXT.JS · TAURI V2 · RUST · PYTHON · FASTAPI · MULTI-AGENT AI WORKFLOWS</text>
  <text x="878" y="274" text-anchor="end" font-size="9.5" font-weight="700" letter-spacing="0.06em" fill="#111811" class="mono ink-fill">CRON 0 0 * * * · AUTO-VERIFIED</text>
</svg>
"""


def render_interests_grid(stats: ProfileStats) -> str:
    """Render Panel 3: 4-column animated manga strip for Code, One Piece, Bleach, Football."""
    username_esc = escape(stats.username)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 245" width="900" height="245" role="img" aria-label="Core Interests Grid for {username_esc}: Code, One Piece, Bleach, Football">
  <style>{COMMON_THEME_CSS}
    .mono {{
      font-family: var(--mono);
    }}
    .panel-enter {{
      opacity: 0;
      transform: translateY(8px);
      animation: panelReveal 0.48s var(--ease-out) both;
    }}
    .delay-0 {{ animation-delay: 0ms; }}
    .delay-1 {{ animation-delay: 80ms; }}
    .delay-2 {{ animation-delay: 160ms; }}
    .delay-3 {{ animation-delay: 240ms; }}
    .code-slash {{
      stroke-dasharray: 100;
      stroke-dashoffset: 100;
      animation: drawStroke 0.7s var(--ease-out) 0.25s forwards;
    }}
    .code-cursor {{
      animation: blink 1.1s steps(2, start) infinite;
    }}
    .compass-needle {{
      transform-origin: 0 0;
      animation: needleSwing 5.5s ease-in-out infinite;
    }}
    .wave-flow {{
      stroke-dasharray: 20 8;
      animation: waveMove 2.8s linear infinite;
    }}
    .wave-flow-alt {{
      stroke-dasharray: 14 10;
      animation: waveMove 3.4s linear infinite reverse;
    }}
    .bankai-slash {{
      stroke-dasharray: 100;
      stroke-dashoffset: 100;
      animation: slashSweep 4.2s var(--ease-out) infinite;
    }}
    .reiatsu-line {{
      stroke-dasharray: 100;
      stroke-dashoffset: 100;
      animation: slashSweep 4.2s var(--ease-out) 0.14s infinite;
    }}
    @keyframes panelReveal {{
      from {{ opacity: 0; transform: translateY(8px); }}
      to {{ opacity: 1; transform: translateY(0); }}
    }}
    @keyframes drawStroke {{
      from {{ stroke-dashoffset: 100; }}
      to {{ stroke-dashoffset: 0; }}
    }}
    @keyframes blink {{
      0%, 49% {{ opacity: 1; }}
      50%, 100% {{ opacity: 0; }}
    }}
    @keyframes needleSwing {{
      0%, 100% {{ transform: rotate(-16deg); }}
      50% {{ transform: rotate(22deg); }}
    }}
    @keyframes waveMove {{
      from {{ stroke-dashoffset: 56; }}
      to {{ stroke-dashoffset: 0; }}
    }}
    @keyframes slashSweep {{
      0% {{ stroke-dashoffset: 100; opacity: 0.2; }}
      22%, 78% {{ stroke-dashoffset: 0; opacity: 1; }}
      94%, 100% {{ stroke-dashoffset: -100; opacity: 0.25; }}
    }}
    @media (prefers-reduced-motion: reduce) {{
      .panel-enter, .code-slash, .code-cursor, .compass-needle,
      .wave-flow, .wave-flow-alt, .bankai-slash, .reiatsu-line {{
        animation: none;
        opacity: 1;
        transform: none;
        stroke-dashoffset: 0;
      }}
    }}
  </style>

  <defs>
    <pattern id="halftone-grid" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(22)">
      <circle cx="2" cy="2" r="1" fill="#111811" class="ink-fill" />
    </pattern>
  </defs>

  <!-- Panel 1: CODE -->
  <g transform="translate(2, 0)">
    <g class="panel-enter delay-0">
      <rect x="0" y="2" width="218" height="241" fill="#FAF7F0" stroke="#111811" stroke-width="2" class="bg-fill ink-stroke" />
      <rect x="1" y="33" width="216" height="112" fill="url(#halftone-grid)" opacity="0.09" />
      <line x1="0" y1="32" x2="218" y2="32" stroke="#111811" stroke-width="1.5" class="ink-stroke" />
      <line x1="0" y1="146" x2="218" y2="146" stroke="#111811" stroke-width="1.5" class="ink-stroke" />

      <rect x="12" y="14" width="6" height="6" fill="#B91C1C" class="accent-fill" />
      <text x="24" y="20.5" font-size="10" font-weight="800" letter-spacing="0.08em" fill="#111811" class="mono ink-fill">01</text>
      <text x="206" y="20.5" text-anchor="end" font-size="9.5" font-weight="600" letter-spacing="0.08em" fill="#525B52" class="mono muted-fill">SYS.DEV</text>

      <!-- Terminal Bracket Glyph -->
      <path d="M 78 70 L 60 86 L 78 102" fill="none" stroke="#111811" stroke-width="2.6" stroke-linecap="square" stroke-linejoin="miter" class="ink-stroke" />
      <path d="M 140 70 L 158 86 L 140 102" fill="none" stroke="#111811" stroke-width="2.6" stroke-linecap="square" stroke-linejoin="miter" class="ink-stroke" />
      <path d="M 118 64 L 100 108" fill="none" stroke="#B91C1C" stroke-width="2.8" stroke-linecap="square" pathLength="100" class="accent-stroke code-slash" />
      <line x1="94" y1="118" x2="124" y2="118" stroke="#111811" stroke-width="2" class="ink-stroke code-cursor" />

      <text x="14" y="169" font-size="14" font-weight="800" letter-spacing="0.08em" fill="#111811" class="mono ink-fill">CODE</text>
      <rect x="14" y="175" width="22" height="2.5" fill="#B91C1C" class="accent-fill" />

      <!-- 2x2 Stack Tags -->
      <rect x="14" y="187" width="90" height="21" fill="#F2EDE2" stroke="#111811" stroke-width="1" class="bg-alt-fill ink-stroke" />
      <text x="59" y="201" text-anchor="middle" font-size="10" font-weight="700" fill="#111811" class="mono ink-fill">Rust</text>

      <rect x="114" y="187" width="90" height="21" fill="#F2EDE2" stroke="#111811" stroke-width="1" class="bg-alt-fill ink-stroke" />
      <text x="159" y="201" text-anchor="middle" font-size="10" font-weight="700" fill="#111811" class="mono ink-fill">Python</text>

      <rect x="14" y="213" width="90" height="21" fill="#F2EDE2" stroke="#111811" stroke-width="1" class="bg-alt-fill ink-stroke" />
      <text x="59" y="227" text-anchor="middle" font-size="10" font-weight="700" fill="#111811" class="mono ink-fill">Next.js</text>

      <rect x="114" y="213" width="90" height="21" fill="#F2EDE2" stroke="#111811" stroke-width="1" class="bg-alt-fill ink-stroke" />
      <text x="159" y="227" text-anchor="middle" font-size="10" font-weight="700" fill="#111811" class="mono ink-fill">Tauri</text>
    </g>
  </g>

  <!-- Panel 2: ONE PIECE -->
  <g transform="translate(228, 0)">
    <g class="panel-enter delay-1">
      <rect x="0" y="2" width="218" height="241" fill="#FAF7F0" stroke="#111811" stroke-width="2" class="bg-fill ink-stroke" />
      <rect x="1" y="33" width="216" height="112" fill="url(#halftone-grid)" opacity="0.09" />
      <line x1="0" y1="32" x2="218" y2="32" stroke="#111811" stroke-width="1.5" class="ink-stroke" />
      <line x1="0" y1="146" x2="218" y2="146" stroke="#111811" stroke-width="1.5" class="ink-stroke" />

      <rect x="12" y="14" width="6" height="6" fill="#111811" class="ink-fill" />
      <text x="24" y="20.5" font-size="10" font-weight="800" letter-spacing="0.08em" fill="#111811" class="mono ink-fill">02</text>
      <text x="206" y="20.5" text-anchor="end" font-size="9.5" font-weight="600" letter-spacing="0.08em" fill="#525B52" class="mono muted-fill">LOG.POSE</text>

      <!-- Log Pose Compass + Flowing Grand Line Waves -->
      <circle cx="109" cy="79" r="24" fill="none" stroke="#111811" stroke-width="1.8" class="ink-stroke" />
      <circle cx="109" cy="79" r="18" fill="none" stroke="#525B52" stroke-width="1" stroke-dasharray="2 3" class="muted-stroke" />
      <line x1="109" y1="51" x2="109" y2="57" stroke="#111811" stroke-width="1.5" class="ink-stroke" />
      <line x1="109" y1="101" x2="109" y2="107" stroke="#111811" stroke-width="1.5" class="ink-stroke" />
      <line x1="81" y1="79" x2="87" y2="79" stroke="#111811" stroke-width="1.5" class="ink-stroke" />
      <line x1="131" y1="79" x2="137" y2="79" stroke="#111811" stroke-width="1.5" class="ink-stroke" />
      <g transform="translate(109, 79)">
        <g class="compass-needle">
          <polygon points="0,-16 4,0 -4,0" fill="#B91C1C" class="accent-fill" />
          <polygon points="0,16 4,0 -4,0" fill="#111811" class="ink-fill" />
          <circle cx="0" cy="0" r="2.2" fill="#FAF7F0" class="bg-fill" />
        </g>
      </g>
      <path d="M 46 119 Q 68 110 89 119 T 131 119 T 172 119" fill="none" stroke="#111811" stroke-width="2" stroke-linecap="round" pathLength="100" class="ink-stroke wave-flow" />
      <path d="M 56 129 Q 76 122 96 129 T 136 129 T 164 129" fill="none" stroke="#B91C1C" stroke-width="1.5" stroke-linecap="round" pathLength="100" class="accent-stroke wave-flow-alt" />

      <text x="14" y="169" font-size="14" font-weight="800" letter-spacing="0.08em" fill="#111811" class="mono ink-fill">ONE PIECE</text>
      <rect x="14" y="175" width="22" height="2.5" fill="#B91C1C" class="accent-fill" />

      <rect x="14" y="191" width="190" height="24" fill="#F2EDE2" stroke="#111811" stroke-width="1" class="bg-alt-fill ink-stroke" />
      <text x="109" y="206.5" text-anchor="middle" font-size="10.5" font-weight="700" fill="#111811" class="mono ink-fill">Grand Line Mindset</text>
      <text x="14" y="230" font-size="8.5" font-weight="600" letter-spacing="0.09em" fill="#525B52" class="mono muted-fill">UNCHARTED ROUTES</text>
    </g>
  </g>

  <!-- Panel 3: BLEACH -->
  <g transform="translate(454, 0)">
    <g class="panel-enter delay-2">
      <rect x="0" y="2" width="218" height="241" fill="#FAF7F0" stroke="#111811" stroke-width="2" class="bg-fill ink-stroke" />
      <rect x="1" y="33" width="216" height="112" fill="url(#halftone-grid)" opacity="0.09" />
      <line x1="0" y1="32" x2="218" y2="32" stroke="#111811" stroke-width="1.5" class="ink-stroke" />
      <line x1="0" y1="146" x2="218" y2="146" stroke="#111811" stroke-width="1.5" class="ink-stroke" />

      <rect x="12" y="14" width="6" height="6" fill="#111811" class="ink-fill" />
      <text x="24" y="20.5" font-size="10" font-weight="800" letter-spacing="0.08em" fill="#111811" class="mono ink-fill">03</text>
      <text x="206" y="20.5" text-anchor="end" font-size="9.5" font-weight="600" letter-spacing="0.08em" fill="#525B52" class="mono muted-fill">REI.ATSU</text>

      <!-- Diagonal Ink-Slash Reveal & Split Crescent Arc -->
      <path d="M 85 71 A 29 29 0 0 1 129 70" fill="none" stroke="#111811" stroke-width="1.8" class="ink-stroke" />
      <path d="M 133 107 A 29 29 0 0 1 89 108" fill="none" stroke="#111811" stroke-width="1.8" class="ink-stroke" />
      <circle cx="109" cy="89" r="34" fill="none" stroke="#525B52" stroke-width="1" stroke-dasharray="3 4" class="muted-stroke" />
      <path d="M 62 126 L 156 52" fill="none" stroke="#111811" stroke-width="3" stroke-linecap="square" pathLength="100" class="ink-stroke bankai-slash" />
      <path d="M 74 128 L 146 71" fill="none" stroke="#B91C1C" stroke-width="1.4" stroke-linecap="square" pathLength="100" class="accent-stroke reiatsu-line" />
      <path d="M 72 107 L 144 50" fill="none" stroke="#B91C1C" stroke-width="1.4" stroke-linecap="square" pathLength="100" class="accent-stroke reiatsu-line" />

      <text x="14" y="169" font-size="14" font-weight="800" letter-spacing="0.08em" fill="#111811" class="mono ink-fill">BLEACH</text>
      <rect x="14" y="175" width="22" height="2.5" fill="#B91C1C" class="accent-fill" />

      <rect x="14" y="191" width="190" height="24" fill="#F2EDE2" stroke="#111811" stroke-width="1" class="bg-alt-fill ink-stroke" />
      <text x="109" y="206.5" text-anchor="middle" font-size="10.5" font-weight="700" fill="#111811" class="mono ink-fill">Bankai Execution</text>
      <text x="14" y="230" font-size="8.5" font-weight="600" letter-spacing="0.09em" fill="#525B52" class="mono muted-fill">PRECISION FOCUS</text>
    </g>
  </g>

  <!-- Panel 4: FOOTBALL -->
  <g transform="translate(680, 0)">
    <g class="panel-enter delay-3">
      <rect x="0" y="2" width="218" height="241" fill="#FAF7F0" stroke="#111811" stroke-width="2" class="bg-fill ink-stroke" />
      <rect x="1" y="33" width="216" height="112" fill="url(#halftone-grid)" opacity="0.09" />
      <line x1="0" y1="32" x2="218" y2="32" stroke="#111811" stroke-width="1.5" class="ink-stroke" />
      <line x1="0" y1="146" x2="218" y2="146" stroke="#111811" stroke-width="1.5" class="ink-stroke" />

      <rect x="12" y="14" width="6" height="6" fill="#111811" class="ink-fill" />
      <text x="24" y="20.5" font-size="10" font-weight="800" letter-spacing="0.08em" fill="#111811" class="mono ink-fill">04</text>
      <text x="206" y="20.5" text-anchor="end" font-size="9.5" font-weight="600" letter-spacing="0.08em" fill="#525B52" class="mono muted-fill">XI.PITCH</text>

      <!-- Tactical Pitch Wireframe + Rolling Ball Path -->
      <rect x="37" y="53" width="144" height="72" fill="none" stroke="#111811" stroke-width="1.6" class="ink-stroke" />
      <line x1="109" y1="53" x2="109" y2="125" stroke="#525B52" stroke-width="1.1" class="muted-stroke" />
      <circle cx="109" cy="89" r="13" fill="none" stroke="#525B52" stroke-width="1.1" class="muted-stroke" />
      <rect x="37" y="71" width="18" height="36" fill="none" stroke="#525B52" stroke-width="1.1" class="muted-stroke" />
      <rect x="163" y="71" width="18" height="36" fill="none" stroke="#525B52" stroke-width="1.1" class="muted-stroke" />

      <path d="M 54 111 Q 98 60 156 76" fill="none" stroke="#B91C1C" stroke-width="1.5" stroke-dasharray="4 3" class="accent-stroke" />
      <circle cx="156" cy="76" r="2.2" fill="#B91C1C" class="accent-fill" />

      <g>
        <animateMotion path="M 54 111 Q 98 60 156 76" dur="3.6s" repeatCount="indefinite" calcMode="spline" keyTimes="0;1" keyPoints="0;1" keySplines="0.23 1 0.32 1" />
        <circle cx="0" cy="0" r="5.5" fill="#FAF7F0" stroke="#111811" stroke-width="1.6" class="bg-fill ink-stroke" />
        <circle cx="0" cy="0" r="2" fill="#B91C1C" class="accent-fill" />
      </g>

      <text x="14" y="169" font-size="14" font-weight="800" letter-spacing="0.08em" fill="#111811" class="mono ink-fill">FOOTBALL</text>
      <rect x="14" y="175" width="22" height="2.5" fill="#B91C1C" class="accent-fill" />

      <rect x="14" y="191" width="190" height="24" fill="#F2EDE2" stroke="#111811" stroke-width="1" class="bg-alt-fill ink-stroke" />
      <text x="109" y="206.5" text-anchor="middle" font-size="10.5" font-weight="700" fill="#111811" class="mono ink-fill">Tactics &amp; Pace</text>
      <text x="14" y="230" font-size="8.5" font-weight="600" letter-spacing="0.09em" fill="#525B52" class="mono muted-fill">TEMPO · VISION · SPACE</text>
    </g>
  </g>
</svg>
"""


def write_validated_svg(path: Path, content: str) -> None:
    """Validate XML well-formedness before writing an SVG file to disk."""
    ET.fromstring(content)
    path.write_text(content, encoding="utf-8", newline="\n")


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    """Parse CLI arguments for local runs and GitHub Actions automation."""
    parser = argparse.ArgumentParser(
        description="Generate animated manga-editorial GitHub profile SVGs."
    )
    parser.add_argument("--username", help="GitHub username to fetch stats for.")
    parser.add_argument("--name", help="Display name shown on the hero banner.")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Skip GitHub API calls and render safe local fallback telemetry.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "assets",
        help="Destination directory for generated SVG files.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Entrypoint: fetch telemetry, generate 3 validated SVGs, and report output."""
    args = parse_args(argv)
    username = resolve_username(args.username)
    stats = fetch_github_stats(username, args.name, offline=args.offline)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    outputs = {
        args.output_dir / "hero-banner.svg": render_hero_banner(stats),
        args.output_dir / "stats-panel.svg": render_stats_panel(stats),
        args.output_dir / "interests-grid.svg": render_interests_grid(stats),
    }

    for out_path, svg_content in outputs.items():
        write_validated_svg(out_path, svg_content)

    print(
        f"Generated 3 SVGs for @{stats.username} ({stats.display_name}) "
        f"[source={stats.source}, commits={stats.commits}, "
        f"repos={stats.public_repos}, stars={stats.stars}, followers={stats.followers}]"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
