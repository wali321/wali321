"""Shared design tokens, CSS styling, and XML/geometry helpers for profile SVGs."""

from __future__ import annotations

from xml.sax.saxutils import escape

COMMON_THEME_CSS = """
    :root {
      --canvas: #FAFAFA;
      --surface: #F4F4F5;
      --surface-elevated: #FFFFFF;
      --border: #E4E4E7;
      --border-strong: #D4D4D8;
      --fg: #09090B;
      --fg-secondary: #3F3F46;
      --fg-muted: #71717A;
      --accent: #EA580C;
      --ok: #16A34A;
      --lang-1: #EA580C;
      --lang-2: #18181B;
      --lang-3: #2563EB;
      --lang-4: #0D9488;
      --lang-5: #71717A;
      --sans: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif;
      --mono: 'Geist Mono', 'JetBrains Mono', 'Fira Code', 'SFMono-Regular', Menlo, Consolas, 'Liberation Mono', monospace;
      --ease-out: cubic-bezier(0.16, 1, 0.3, 1);
    }
    @media (prefers-color-scheme: dark) {
      :root {
        --canvas: #09090B;
        --surface: #111114;
        --surface-elevated: #16161A;
        --border: #232329;
        --border-strong: #32323A;
        --fg: #FAFAFA;
        --fg-secondary: #D4D4D8;
        --fg-muted: #A1A1AA;
        --accent: #F97316;
        --ok: #22C55E;
        --lang-1: #F97316;
        --lang-2: #FAFAFA;
        --lang-3: #60A5FA;
        --lang-4: #2DD4BF;
        --lang-5: #71717A;
      }
    }
    .canvas-fill { fill: var(--canvas); }
    .surface-fill { fill: var(--surface); }
    .elevated-fill { fill: var(--surface-elevated); }
    .fg-fill { fill: var(--fg); }
    .secondary-fill { fill: var(--fg-secondary); }
    .muted-fill { fill: var(--fg-muted); }
    .accent-fill { fill: var(--accent); }
    .ok-fill { fill: var(--ok); }
    .border-strong-fill { fill: var(--border-strong); }
    .canvas-stroke { stroke: var(--canvas); }
    .border-stroke { stroke: var(--border); }
    .border-strong-stroke { stroke: var(--border-strong); }
    .fg-stroke { stroke: var(--fg); }
    .muted-stroke { stroke: var(--fg-muted); }
    .accent-stroke { stroke: var(--accent); }
    .ok-stroke { stroke: var(--ok); }
    .sans { font-family: var(--sans); }
    .mono { font-family: var(--mono); }
    .num { font-variant-numeric: tabular-nums; }
"""


def xml_escape(text: str) -> str:
    """Escape text safely for XML/SVG attribute and element bodies."""
    return escape(text, {"'": "&apos;", '"': "&quot;"})


def truncate_words(text: str, max_len: int = 58) -> str:
    """Truncate text cleanly at a word boundary without exceeding max_len."""
    cleaned = " ".join((text or "").split())
    limit = max(2, max_len)
    if len(cleaned) <= limit:
        return cleaned
    window = cleaned[: limit - 1]
    if cleaned[limit - 1].isspace() or window.endswith(" "):
        clipped = window.rstrip(" ,;:-.")
    elif " " in window:
        clipped = window.rsplit(" ", 1)[0].rstrip(" ,;:-.")
    else:
        clipped = window
    return f"{clipped}…"


def pill_width(label: str, padding: int = 18, char_w: float = 6.8) -> int:
    """Compute a crisp integer pill width for monospace stack badges."""
    return round(len(label) * char_w + padding)
