"""Programmatic animated SVG profile generator for GitHub username/username repos.

Fetches live GitHub telemetry via GraphQL (when GITHUB_TOKEN is available)
or public REST APIs, falls back cleanly when offline or rate-limited, and writes
``assets/hero-banner.svg`` and ``assets/stats-panel.svg``.
"""

from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.svg_hero import render_hero_banner  # noqa: E402
from scripts.svg_stats import render_stats_panel  # noqa: E402
from scripts.telemetry import fetch_github_stats, resolve_username  # noqa: E402


def write_validated_svg(path: Path, content: str) -> None:
    """Validate XML well-formedness before writing an SVG file to disk."""
    ET.fromstring(content)
    path.write_text(content, encoding="utf-8", newline="\n")


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    """Parse CLI arguments for local runs and GitHub Actions automation."""
    parser = argparse.ArgumentParser(
        description="Generate animated Swiss-Geist schematic GitHub profile SVGs."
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
        default=REPO_ROOT / "assets",
        help="Destination directory for generated SVG files.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Entrypoint: fetch telemetry, generate 2 validated SVGs, and report output."""
    args = parse_args(argv)
    username = resolve_username(args.username)
    stats = fetch_github_stats(username, args.name, offline=args.offline)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    outputs = {
        args.output_dir / "hero-banner.svg": render_hero_banner(stats),
        args.output_dir / "stats-panel.svg": render_stats_panel(stats),
    }

    for out_path, svg_content in outputs.items():
        write_validated_svg(out_path, svg_content)

    print(
        f"Generated 2 SVGs for @{stats.username} ({stats.display_name}) "
        f"[source={stats.source}, commits={stats.commits}, "
        f"repos={stats.public_repos}, stars={stats.stars}, followers={stats.followers}]"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
