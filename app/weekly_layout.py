"""Pure presentation geometry; no planning or storage dependencies."""
from dataclasses import dataclass

@dataclass(frozen=True)
class CardGeometry:
    columns: int
    width: int
    height: int
    rows: int
    needs_scroll: bool


def card_width(viewport_width, horizontal_margins=24, gap=12, minimum=180, maximum=340):
    usable = max(1, viewport_width - horizontal_margins)
    columns = next((n for n in (4, 3, 2, 1) if n * minimum + (n-1)*gap <= usable), 1)
    return columns, max(1, min(maximum, (usable - (columns-1)*gap)//columns))


def card_geometry(viewport_width, viewport_height, content_height, horizontal_margins=24,
                  vertical_margins=16, gap=12, minimum=180, maximum=340, day_count=7):
    columns, width = card_width(viewport_width, horizontal_margins, gap, minimum, maximum)
    rows = max(1, (day_count + columns - 1)//columns)
    available = max(0, (viewport_height - vertical_margins - (rows-1)*gap)//rows)
    # Prefer compact cards; never compress below the actual text layout.
    height = max(content_height, min(252, available))
    return CardGeometry(columns, width, height, rows,
                        rows*height + (rows-1)*gap + vertical_margins > viewport_height)
