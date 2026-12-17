"""Panel 2 SVG renderer: Swiss-grid GitHub telemetry, languages, repositories, and 24W cadence."""

from __future__ import annotations

from typing import Dict, List, Tuple

from scripts.telemetry import ProfileStats, RepoSummary
from scripts.theme import COMMON_THEME_CSS, truncate_words, xml_escape

LANG_HEX_FALLBACKS: Tuple[str, ...] = (
    "#EA580C",
    "#18181B",
    "#2563EB",
    "#0D9488",
    "#71717A",
)


def _compute_spectrum_segments(
    languages: List[Tuple[str, float]], total_width: float = 394.0, gap: float = 2.0
) -> List[Tuple[float, float, str, str]]:
    """Compute proportional x, width, fallback hex, and CSS class for up to 5 segments."""
    langs = languages[:5]
    n = len(langs)
    if n == 0:
        return []

    usable_w = total_width - gap * max(0, n - 1)
    total_pct = sum(max(0.0, pct) for _, pct in langs)
    if total_pct > 0.0:
        raw_widths = [(max(0.0, pct) / total_pct) * usable_w for _, pct in langs]
    else:
        raw_widths = [usable_w / n for _ in langs]

    min_seg = 2.0 if usable_w >= 2.0 * n else usable_w / n
    widths = [max(min_seg, w) for w in raw_widths]
    excess = sum(widths) - usable_w
    if abs(excess) > 1e-6:
        widest_idx = max(range(n), key=lambda idx: widths[idx])
        widths[widest_idx] = max(min_seg, widths[widest_idx] - excess)

    segments: List[Tuple[float, float, str, str]] = []
    cur_x = 0.0
    for idx, seg_w in enumerate(widths):
        w_final = max(1.0, total_width - cur_x) if idx == n - 1 else round(seg_w, 1)
        hex_color = LANG_HEX_FALLBACKS[idx]
        css_cls = f"lang-{idx + 1}-fill"
        segments.append((cur_x, w_final, hex_color, css_cls))
        cur_x += w_final + gap

    return segments


def _repo_card_svg(
    repo: RepoSummary,
    idx: int,
    card_y: int,
    lang_styles: Dict[str, Tuple[str, str]],
) -> str:
    """Render a single compact repository summary card inside the lower-right bento."""
    name_esc = xml_escape(truncate_words(repo.name, 26))
    desc_esc = xml_escape(truncate_words(repo.description, 60))
    raw_lang = (repo.language or "Unknown").strip()
    lang_label = truncate_words(raw_lang, 16)
    lang_esc = xml_escape(lang_label)

    lang_key = raw_lang.lower()
    if lang_key in lang_styles:
        dot_hex, dot_cls = lang_styles[lang_key]
    elif lang_key in ("", "unknown"):
        dot_hex, dot_cls = "#71717A", "muted-fill"
    else:
        dot_hex, dot_cls = "#EA580C", "accent-fill"

    swatch_x = 381 - round(len(lang_label) * 6.4) - 12

    return f"""    <g transform="translate(478, {card_y})">
      <g class="repo-card">
        <rect x="0.5" y="0.5" width="393" height="50" rx="6" fill="#F4F4F5" stroke="#E4E4E7" stroke-width="1" class="surface-fill border-stroke" />
        <rect x="12" y="11" width="10" height="10" rx="2" fill="none" stroke="#71717A" stroke-width="1.2" class="muted-stroke" />
        <circle cx="17" cy="16" r="1.8" fill="#71717A" class="muted-fill" />
        <text x="28" y="20" font-size="12" font-weight="600" fill="#09090B" class="mono fg-fill">{name_esc}</text>
        <rect x="{swatch_x}" y="13.5" width="6" height="6" rx="1.5" fill="{dot_hex}" class="{dot_cls}" />
        <text x="381" y="20" text-anchor="end" font-size="10.5" fill="#71717A" class="mono muted-fill">{lang_esc}</text>
        <text x="12" y="38" font-size="11" fill="#71717A" class="sans muted-fill">{desc_esc}</text>
      </g>
    </g>"""


def render_stats_panel(stats: ProfileStats) -> str:
    """Render Panel 2: Swiss-grid telemetry, language spectrum, featured repos, and 24W cadence."""
    username_esc = xml_escape(stats.username)
    top_langs = stats.languages[:5]

    lang_desc = (
        ", ".join(f"{name} {pct:.1f}%" for name, pct in top_langs) or "unavailable"
    )
    desc_esc = xml_escape(
        f"GitHub telemetry for @{stats.username}: {stats.commits:,} commits, "
        f"{stats.public_repos:,} public repositories, {stats.stars:,} stars, "
        f"{stats.followers:,} followers. Top languages: {lang_desc}."
    )

    metrics = [
        (28, "Commits", "all-time", f"{stats.commits:,}", True),
        (253, "Repositories", "public", f"{stats.public_repos:,}", False),
        (478, "Stars", "earned", f"{stats.stars:,}", False),
        (703, "Followers", "network", f"{stats.followers:,}", False),
    ]
    metric_nodes: List[str] = []
    for idx, (x_pos, label, tag, value, is_accent) in enumerate(metrics):
        tag_hex = "#EA580C" if is_accent else "#71717A"
        tag_cls = "mono accent-fill" if is_accent else "mono muted-fill"
        metric_nodes.append(
            f"""    <g transform="translate({x_pos}, 54)">
      <g class="metric-cell">
        <text x="0" y="14" font-size="11.5" font-weight="500" fill="#71717A" class="sans muted-fill">{label}</text>
        <text x="170" y="14" text-anchor="end" font-size="10" fill="{tag_hex}" class="{tag_cls}">{tag}</text>
        <text x="0" y="52" font-size="28" font-weight="700" letter-spacing="-0.02em" fill="#09090B" class="mono num fg-fill">{xml_escape(value)}</text>
      </g>
    </g>"""
        )

    spectrum_segments = _compute_spectrum_segments(top_langs)
    spectrum_rects = "\n".join(
        f'        <rect x="{seg_x:.1f}" y="0" width="{seg_w:.1f}" height="8" fill="{hex_color}" class="{css_cls}" />'
        for seg_x, seg_w, hex_color, css_cls in spectrum_segments
    )

    lang_styles: Dict[str, Tuple[str, str]] = {}
    lang_rows: List[str] = []
    for idx, (lang_name, pct) in enumerate(top_langs):
        row_y = 198 + idx * 23
        hex_color = LANG_HEX_FALLBACKS[idx]
        css_cls = f"lang-{idx + 1}-fill"
        lang_styles[lang_name.strip().lower()] = (hex_color, css_cls)

        lang_esc = xml_escape(truncate_words(lang_name, 16))
        bar_w = max(4.0, min(196.0, (pct / 100.0) * 196.0))
        lang_rows.append(
            f"""    <g>
      <rect x="28" y="{row_y - 6.5:.1f}" width="7" height="7" rx="2" fill="{hex_color}" class="{css_cls}" />
      <text x="43" y="{row_y}" font-size="12" font-weight="500" fill="#09090B" class="sans fg-fill">{lang_esc}</text>
      <rect x="158" y="{row_y - 5}" width="196" height="5" rx="2.5" fill="#F4F4F5" class="surface-fill" />
      <g transform="translate(158, {row_y - 5})">
        <rect x="0" y="0" width="{bar_w:.1f}" height="5" rx="2.5" fill="{hex_color}" class="{css_cls}" />
      </g>
      <text x="422" y="{row_y}" text-anchor="end" font-size="11.5" fill="#3F3F46" class="mono num secondary-fill">{pct:.1f}%</text>
    </g>"""
        )

    if not lang_rows:
        lang_rows.append(
            '    <text x="28" y="202" font-size="11.5" fill="#71717A" class="sans muted-fill">No public language telemetry</text>'
        )

    featured = stats.featured_repos[:2]
    repo_cards: List[str] = []
    if featured:
        card_ys = (168, 226)
        for idx, repo in enumerate(featured):
            repo_cards.append(_repo_card_svg(repo, idx, card_ys[idx], lang_styles))
    else:
        repo_cards.append(
            """    <g transform="translate(478, 168)">
      <g class="repo-card">
        <rect x="0.5" y="0.5" width="393" height="50" rx="6" fill="#F4F4F5" stroke="#E4E4E7" stroke-width="1" class="surface-fill border-stroke" />
        <text x="16" y="30" font-size="11.5" fill="#71717A" class="sans muted-fill">No featured public repositories</text>
      </g>
    </g>"""
        )

    raw_cadence = list(stats.weekly_cadence)
    cadence = ([0] * max(0, 24 - len(raw_cadence)) + raw_cadence)[-24:]
    max_cadence = max(cadence) if cadence else 0
    cadence_bars: List[str] = []
    peak_idx = 0
    for idx, count in enumerate(cadence):
        bar_x = 688.0 + idx * 7.8
        if max_cadence > 0:
            ratio = max(0.0, float(count)) / float(max_cadence)
            bar_h = 4.0 + ratio * 10.0
            is_peak = count >= 0.65 * max_cadence
        else:
            bar_h = 4.0
            is_peak = False
        bar_y = 300.0 - bar_h
        bar_hex = "#EA580C" if is_peak else "#D4D4D8"
        if is_peak:
            bar_cls = f"accent-fill cadence-peak peak-{peak_idx % 3}"
            peak_idx += 1
        else:
            bar_cls = "border-strong-fill"
        cadence_bars.append(
            f'    <rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="4" height="{bar_h:.1f}" rx="1.5" fill="{bar_hex}" class="{bar_cls}" />'
        )

    metrics_svg = "\n".join(metric_nodes)
    langs_svg = "\n".join(lang_rows)
    repos_svg = "\n".join(repo_cards)
    cadence_svg = "\n".join(cadence_bars)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 316" width="900" height="316" role="img" aria-labelledby="stats-title stats-desc">
  <title id="stats-title">GitHub Telemetry and Languages for @{username_esc}</title>
  <desc id="stats-desc">{desc_esc}</desc>
  <style>{COMMON_THEME_CSS}
    .lang-1-fill {{ fill: var(--lang-1); }}
    .lang-2-fill {{ fill: var(--lang-2); }}
    .lang-3-fill {{ fill: var(--lang-3); }}
    .lang-4-fill {{ fill: var(--lang-4); }}
    .lang-5-fill {{ fill: var(--lang-5); }}
    .sync-halo {{
      transform-box: fill-box;
      transform-origin: center;
      animation: syncPulse 2.8s ease-in-out infinite;
    }}
    .cadence-peak {{
      animation: cadenceBreath 3.2s ease-in-out infinite;
    }}
    .peak-0 {{ animation-delay: 0s; }}
    .peak-1 {{ animation-delay: 0.45s; }}
    .peak-2 {{ animation-delay: 0.9s; }}
    @keyframes syncPulse {{
      0%, 100% {{ transform: scale(1); opacity: 0.28; }}
      50% {{ transform: scale(1.45); opacity: 0.08; }}
    }}
    @keyframes cadenceBreath {{
      0%, 100% {{ opacity: 1; }}
      50% {{ opacity: 0.68; }}
    }}
    @media (prefers-reduced-motion: reduce) {{
      .sync-halo, .cadence-peak {{
        animation: none;
        transform: none;
        opacity: 1;
      }}
      .sync-halo {{
        opacity: 0.25;
      }}
    }}
  </style>

  <defs>
    <clipPath id="stats-clip">
      <rect x="1" y="1" width="898" height="314" rx="11.5" />
    </clipPath>
    <clipPath id="spectrum-clip">
      <rect x="0" y="0" width="394" height="8" rx="4" />
    </clipPath>
  </defs>

  <g clip-path="url(#stats-clip)">
    <!-- Canvas Background & Hairline Grid -->
    <rect x="0" y="0" width="900" height="316" fill="#FAFAFA" class="canvas-fill" />
    <line x1="0.5" y1="38.5" x2="899.5" y2="38.5" stroke="#E4E4E7" stroke-width="1" class="border-stroke" />
    <line x1="0.5" y1="128.5" x2="899.5" y2="128.5" stroke="#E4E4E7" stroke-width="1" class="border-stroke" />
    <line x1="225.5" y1="38.5" x2="225.5" y2="128.5" stroke="#E4E4E7" stroke-width="1" class="border-stroke" />
    <line x1="450.5" y1="38.5" x2="450.5" y2="128.5" stroke="#E4E4E7" stroke-width="1" class="border-stroke" />
    <line x1="675.5" y1="38.5" x2="675.5" y2="128.5" stroke="#E4E4E7" stroke-width="1" class="border-stroke" />
    <line x1="450.5" y1="128.5" x2="450.5" y2="315.5" stroke="#E4E4E7" stroke-width="1" class="border-stroke" />

    <!-- Top Header -->
    <text x="28" y="24" font-size="12.5" font-weight="600" fill="#09090B" class="sans fg-fill">GitHub Telemetry</text>
    <text x="148" y="24" font-size="11" fill="#71717A" class="mono muted-fill">@{username_esc}</text>
    <text x="856" y="24" text-anchor="end" font-size="10" fill="#71717A" class="mono muted-fill">SINCE {stats.created_year} · DAILY SYNC 00:00 UTC</text>
    <circle cx="869" cy="19.5" r="4.5" fill="#16A34A" opacity="0.28" class="ok-fill sync-halo" />
    <circle cx="869" cy="19.5" r="2.5" fill="#16A34A" class="ok-fill" />

    <!-- Upper 4-Column Metric Strip -->
{metrics_svg}

    <!-- Lower Left: Languages -->
    <text x="28" y="156" font-size="13" font-weight="600" fill="#09090B" class="sans fg-fill">Languages</text>
    <text x="422" y="156" text-anchor="end" font-size="10.5" fill="#71717A" class="mono muted-fill">byte share</text>
    <rect x="28" y="168" width="394" height="8" rx="4" fill="#F4F4F5" class="surface-fill" />
    <g transform="translate(28, 168)" clip-path="url(#spectrum-clip)">
      <g>
{spectrum_rects}
      </g>
    </g>
{langs_svg}

    <!-- Lower Right: Active Repositories & 24W Cadence -->
    <text x="478" y="156" font-size="13" font-weight="600" fill="#09090B" class="sans fg-fill">Active Repositories</text>
    <text x="872" y="156" text-anchor="end" font-size="10.5" fill="#71717A" class="mono muted-fill">featured</text>
{repos_svg}
    <text x="478" y="297" font-size="10" fill="#71717A" class="mono muted-fill">COMMIT CADENCE · 24W</text>
{cadence_svg}
  </g>

  <rect x="0.5" y="0.5" width="899" height="315" rx="12" fill="none" stroke="#E4E4E7" stroke-width="1" class="border-stroke" />
</svg>
"""
