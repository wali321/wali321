"""Hero banner SVG renderer (Panel 1) with multi-agent topology schematic."""

from __future__ import annotations

from typing import List, Tuple

from scripts.telemetry import ProfileStats
from scripts.theme import COMMON_THEME_CSS, pill_width, xml_escape

STACK_PILLS: Tuple[str, ...] = (
    "Rust",
    "Tauri v2",
    "TypeScript",
    "Next.js",
    "Python",
    "SQLite WAL",
)

FOCUS_LINES: Tuple[str, ...] = (
    "Multi-agent desktop mux · Rust + Tauri v2 + ConPTY",
    "JSON-RPC 2.0 agent buses · isolated Git worktrees",
    "Empirical agent action-abstention & safety evals",
    "Full-stack TypeScript · Next.js · Python · SQLite",
    "Multi-agent desktop mux · Rust + Tauri v2 + ConPTY",
)

WORKER_NODES: Tuple[Tuple[float, str, str, str], ...] = (
    (85.5, "worktree.01", "rust · conpty", "1"),
    (157.5, "worktree.02", "python · eval", "2"),
    (229.5, "worktree.03", "ts · next.js", "3"),
)

PCB_TRACES: Tuple[Tuple[str, str], ...] = (
    (
        "1",
        "M 656.5 157.5 L 676.5 157.5 Q 682.5 157.5 682.5 151.5 "
        "L 682.5 91.5 Q 682.5 85.5 688.5 85.5 L 708.5 85.5",
    ),
    ("2", "M 656.5 157.5 L 708.5 157.5"),
    (
        "3",
        "M 656.5 157.5 L 676.5 157.5 Q 682.5 157.5 682.5 163.5 "
        "L 682.5 223.5 Q 682.5 229.5 688.5 229.5 L 708.5 229.5",
    ),
)

CROSSHAIR_CENTERS: Tuple[Tuple[float, float], ...] = (
    (554.5, 52.5),
    (885.5, 52.5),
    (554.5, 262.5),
    (885.5, 262.5),
)


def _name_font_size(display_name: str) -> int:
    """Select display name font size based on character length."""
    length = len(display_name)
    if length <= 22:
        return 32
    if length <= 27:
        return 27
    return 23


def _render_crosshairs() -> str:
    """Render 1px corner registration crosshairs for the schematic bay."""
    arm = 4.0
    parts: List[str] = []
    for cx, cy in CROSSHAIR_CENTERS:
        parts.append(
            f'    <path d="M {cx - arm:.1f} {cy:.1f} H {cx + arm:.1f} '
            f'M {cx:.1f} {cy - arm:.1f} V {cy + arm:.1f}" '
            'fill="none" stroke="#D4D4D8" stroke-width="1" class="border-strong-stroke" />'
        )
    return "\n".join(parts)


def _render_focus_lines() -> str:
    """Render the five vertically stacked focus readout rows."""
    lines: List[str] = []
    for idx, line in enumerate(FOCUS_LINES):
        y_pos = idx * 32
        lines.append(
            f'        <text x="0" y="{y_pos}" font-size="11.5" font-weight="500" '
            f'fill="#09090B" class="mono fg-fill">{xml_escape(line)}</text>'
        )
    return "\n".join(lines)


def _render_stack_pills() -> str:
    """Render bottom monochrome stack pills with 8px horizontal gaps."""
    x_cursor = 32.5
    parts: List[str] = []
    for label in STACK_PILLS:
        width = pill_width(label)
        text_cx = x_cursor + (width / 2.0)
        label_esc = xml_escape(label)
        parts.append(
            f'  <rect x="{x_cursor:.1f}" y="224.5" width="{width}" height="23" rx="5" '
            'fill="#FFFFFF" stroke="#E4E4E7" stroke-width="1" '
            'class="elevated-fill border-stroke" />\n'
            f'  <text x="{text_cx:.1f}" y="239.5" text-anchor="middle" '
            'font-size="10.5" font-weight="500" fill="#3F3F46" '
            f'class="mono secondary-fill">{label_esc}</text>'
        )
        x_cursor += width + 8
    return "\n".join(parts)


def _render_schematic_bay() -> str:
    """Render the supervisor node, PCB traces, animated packets, and worker nodes."""
    parts: List[str] = [
        '  <!-- Supervisor Node -->',
        '  <rect x="564.5" y="127.5" width="92" height="60" rx="6" '
        'fill="#FFFFFF" stroke="#D4D4D8" stroke-width="1" '
        'class="elevated-fill border-strong-stroke" />',
        '  <text x="610.5" y="152" text-anchor="middle" font-size="11.5" '
        'font-weight="700" fill="#09090B" class="mono fg-fill">CORE</text>',
        '  <text x="610.5" y="168" text-anchor="middle" font-size="9.5" '
        'font-weight="500" fill="#71717A" class="mono muted-fill">supervisor</text>',
        '  <circle cx="656.5" cy="157.5" r="3" fill="#EA580C" class="accent-fill" />',
        "",
        "  <!-- Orthogonal PCB Traces & Animated Signal Packets -->",
    ]

    for idx, path_d in PCB_TRACES:
        parts.append(
            f'  <path d="{path_d}" fill="none" stroke="#D4D4D8" stroke-width="1" '
            'class="border-strong-stroke" />'
        )
        parts.append(
            f'  <path d="{path_d}" fill="none" stroke="#EA580C" stroke-width="1.75" '
            'stroke-linecap="round" pathLength="100" '
            f'class="accent-stroke packet-trace trace-{idx}" />'
        )

    parts.append("")
    parts.append("  <!-- Worker Nodes -->")
    for cy, title, subtitle, idx in WORKER_NODES:
        top_y = cy - 22.0
        parts.append(
            f'  <rect x="708.5" y="{top_y:.1f}" width="167" height="44" rx="6" '
            'fill="#FFFFFF" stroke="#D4D4D8" stroke-width="1" '
            'class="elevated-fill border-strong-stroke" />'
        )
        parts.append(
            f'  <circle cx="708.5" cy="{cy:.1f}" r="2.5" fill="#71717A" class="muted-fill" />'
        )
        parts.append(
            f'  <text x="720" y="{cy - 3:.1f}" font-size="11" font-weight="700" '
            f'fill="#09090B" class="mono fg-fill">{xml_escape(title)}</text>'
        )
        parts.append(
            f'  <text x="720" y="{cy + 12:.1f}" font-size="9.5" font-weight="500" '
            f'fill="#71717A" class="mono muted-fill">{xml_escape(subtitle)}</text>'
        )
        parts.append(
            f'  <circle cx="860" cy="{cy:.1f}" r="3" fill="#16A34A" '
            f'class="ok-fill node-ack ack-{idx}" />'
        )

    return "\n".join(parts)


def render_hero_banner(stats: ProfileStats) -> str:
    """Render Panel 1: Precision engineering identity banner and topology schematic."""
    username_raw = stats.username or "developer"
    display_raw = (stats.display_name or username_raw).strip() or username_raw
    username_esc = xml_escape(username_raw)
    name_esc = xml_escape(display_raw)
    name_size = _name_font_size(display_raw)

    crosshairs_svg = _render_crosshairs()
    focus_lines_svg = _render_focus_lines()
    pills_svg = _render_stack_pills()
    schematic_svg = _render_schematic_bay()

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 276" width="900" height="276" role="img" aria-labelledby="hero-title hero-desc">
  <title id="hero-title">{username_esc} — Systems &amp; AI Engineering Profile</title>
  <desc id="hero-desc">Engineering profile banner for {name_esc} (@{username_esc}) detailing core stack and ACP JSON-RPC 2.0 multi-agent runtime topology.</desc>
  <style>{COMMON_THEME_CSS}
    .led-halo {{
      transform-box: fill-box;
      transform-origin: center;
      animation: ledPulse 2.8s ease-in-out infinite;
    }}
    .cursor-bar {{
      animation: cursorBlink 1.05s steps(2, start) infinite;
    }}
    .focus-roller {{
      animation: focusCycle 14s var(--ease-out) infinite;
    }}
    .packet-trace {{
      stroke-dasharray: 20 120;
      stroke-dashoffset: 22;
      opacity: 0;
      animation: packetFlow 3.45s linear infinite;
    }}
    .trace-1 {{ animation-delay: 0s; }}
    .trace-2 {{ animation-delay: 1.15s; }}
    .trace-3 {{ animation-delay: 2.3s; }}
    .node-ack {{
      transform-box: fill-box;
      transform-origin: center;
      opacity: 0.45;
      animation: nodeAck 3.45s ease-out infinite both;
    }}
    .ack-1 {{ animation-delay: 0.7s; }}
    .ack-2 {{ animation-delay: 1.85s; }}
    .ack-3 {{ animation-delay: 3.0s; }}
    @keyframes ledPulse {{
      0%, 100% {{ transform: scale(1); opacity: 0.25; }}
      50% {{ transform: scale(1.45); opacity: 0.08; }}
    }}
    @keyframes cursorBlink {{
      0%, 49% {{ opacity: 1; }}
      50%, 100% {{ opacity: 0; }}
    }}
    @keyframes focusCycle {{
      0%, 18% {{ transform: translateY(0px); }}
      25%, 43% {{ transform: translateY(-32px); }}
      50%, 68% {{ transform: translateY(-64px); }}
      75%, 93% {{ transform: translateY(-96px); }}
      100% {{ transform: translateY(-128px); }}
    }}
    @keyframes packetFlow {{
      0% {{ stroke-dashoffset: 22; opacity: 0; }}
      8% {{ opacity: 1; }}
      55% {{ stroke-dashoffset: -105; opacity: 1; }}
      60%, 100% {{ stroke-dashoffset: -105; opacity: 0; }}
    }}
    @keyframes nodeAck {{
      0%, 15% {{ transform: scale(1); opacity: 0.45; }}
      26%, 36% {{ transform: scale(1.35); opacity: 1; }}
      58%, 100% {{ transform: scale(1); opacity: 0.45; }}
    }}
    @media (prefers-reduced-motion: reduce) {{
      .cursor-bar, .focus-roller, .packet-trace, .node-ack, .led-halo {{
        animation: none;
        transform: none;
        opacity: 1;
      }}
      .packet-trace {{
        opacity: 0;
      }}
      .led-halo {{
        opacity: 0.25;
      }}
    }}
  </style>

  <defs>
    <clipPath id="hero-clip">
      <rect x="1" y="1" width="898" height="274" rx="11.5" />
    </clipPath>
    <clipPath id="focus-clip">
      <rect x="62" y="174" width="436" height="30" />
    </clipPath>
    <pattern id="hero-dots" width="16" height="16" patternUnits="userSpaceOnUse">
      <circle cx="8" cy="8" r="0.75" fill="#D4D4D8" class="border-strong-fill" />
    </pattern>
  </defs>

  <!-- Clipped Chassis Surface & Recessed Schematic Bay -->
  <g clip-path="url(#hero-clip)">
    <rect x="0" y="0" width="900" height="276" fill="#FAFAFA" class="canvas-fill" />
    <rect x="540" y="38" width="360" height="238" fill="#F4F4F5" class="surface-fill" />
    <rect x="540" y="38" width="360" height="238" fill="url(#hero-dots)" opacity="0.65" />
{crosshairs_svg}
  </g>

  <!-- Crisp 1px Structural Chassis & Dividers -->
  <rect x="0.5" y="0.5" width="899" height="275" rx="12" fill="none" stroke="#E4E4E7" stroke-width="1" class="border-stroke" />
  <line x1="0.5" y1="38.5" x2="899.5" y2="38.5" stroke="#E4E4E7" stroke-width="1" class="border-stroke" />
  <line x1="540.5" y1="0.5" x2="540.5" y2="275.5" stroke="#E4E4E7" stroke-width="1" class="border-stroke" />

  <!-- Top Instrument Bar -->
  <circle cx="28" cy="19.5" r="5" fill="#16A34A" opacity="0.25" class="ok-fill led-halo" />
  <circle cx="28" cy="19.5" r="2.75" fill="#16A34A" class="ok-fill" />
  <text x="40" y="23" font-size="11" font-weight="500" fill="#3F3F46" class="mono secondary-fill">@{username_esc} // systems.online</text>
  <text x="524" y="23" text-anchor="end" font-size="10" font-weight="500" letter-spacing="0.06em" fill="#71717A" class="mono muted-fill">RUST · TAURI V2 · TS · PYTHON</text>
  <text x="560" y="23" font-size="10.5" font-weight="500" fill="#71717A" class="mono muted-fill">runtime.topology</text>
  <text x="876" y="23" text-anchor="end" font-size="10" font-weight="600" letter-spacing="0.05em" fill="#3F3F46" class="mono secondary-fill">ACP // JSON-RPC 2.0</text>

  <!-- Left Identity Bay -->
  <text x="32" y="96" font-size="{name_size}" font-weight="700" letter-spacing="-0.03em" fill="#09090B" class="sans fg-fill">{name_esc}<tspan class="cursor-bar accent-fill" fill="#EA580C" dx="5">|</tspan></text>
  <text x="32" y="128" font-size="14" font-weight="400" fill="#3F3F46" class="sans secondary-fill">Systems &amp; AI engineer building deterministic developer tools,</text>
  <text x="32" y="150" font-size="14" font-weight="400" fill="#3F3F46" class="sans secondary-fill">multi-agent desktop runtimes, and empirical evaluation suites.</text>

  <!-- Kinetic Focus Readout -->
  <rect x="32.5" y="172.5" width="475" height="33" rx="6" fill="#F4F4F5" stroke="#E4E4E7" stroke-width="1" class="surface-fill border-stroke" />
  <text x="46" y="193.5" font-size="12" font-weight="700" fill="#EA580C" class="mono accent-fill">&gt;</text>
  <g clip-path="url(#focus-clip)">
    <g transform="translate(64, 193.5)">
      <g class="focus-roller">
{focus_lines_svg}
      </g>
    </g>
  </g>

  <!-- Stack Pills -->
{pills_svg}

  <!-- Right Multi-Agent Schematic Bay -->
{schematic_svg}
</svg>
"""
