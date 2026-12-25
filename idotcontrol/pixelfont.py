"""Two small pixel fonts for clocks: capital letters, digits and a few signs, in several sizes."""

from __future__ import annotations

# Five rows per character, one octal digit per row, the highest bit is the leftmost of three columns.
_SMALL = {
    **dict(
        zip("0123456789", "75557 26227 71747 71717 55711 74717 74757 71111 75757 75717".split(), strict=True)
    ),
    **dict(
        zip(
            "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
            "25755 65656 34443 65556 74647 74644 34553 55755 72227 11152 55655 44447 57755 65555 25552 65644 "
            "25563 65655 34216 72222 55557 55552 55775 55255 55222 71247".split(),
            strict=True,
        )
    ),
    "/": "11244",
    "-": "00700",
    "%": "51245",
}

# One hexadecimal byte per column, the lowest bit is the top of seven rows.
_MEDIUM = {
    **dict(
        zip(
            "0123456789",
            "3e5149453e 00427f4000 4261514946 2141454b31 1814127f10 2745454539 3c4a494930 0171090503 "
            "3649494936 064949291e".split(),
            strict=True,
        )
    ),
    **dict(
        zip(
            "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
            "7e1111117e 7f49494936 3e41414122 7f4141221c 7f49494941 7f09090901 3e4149497a 7f0808087f "
            "00417f4100 2040413f01 7f08142241 7f40404040 7f020c027f 7f0408107f 3e4141413e 7f09090906 "
            "3e4151215e 7f09192946 4649494931 01017f0101 3f4040403f 1f2040201f 3f4038403f 6314081463 "
            "0708700807 6151494543".split(),
            strict=True,
        )
    ),
    ":": "14",
    ".": "40",
    "/": "601c03",
    "-": "080808",
    "%": "2313086462",
    "°": "070507",
    " ": "0000",
}

Glyph = tuple[int, frozenset[tuple[int, int]]]
"""Width and the lit pixels as (x, y)."""


def _from_rows(rows: str) -> Glyph:
    return 3, frozenset((x, y) for y, row in enumerate(rows) for x in range(3) if int(row) >> (2 - x) & 1)


def _from_columns(columns: str) -> Glyph:
    data = bytes.fromhex(columns)
    return len(data), frozenset((x, y) for x, column in enumerate(data) for y in range(7) if column >> y & 1)


_SMALL_GLYPHS: dict[str, Glyph] = {char: _from_rows(rows) for char, rows in _SMALL.items()} | {
    ":": (1, frozenset({(0, 1), (0, 3)})),
    ".": (1, frozenset({(0, 4)})),
    " ": (2, frozenset()),
    "°": (2, frozenset({(0, 0), (1, 0), (0, 1), (1, 1)})),
}
_MEDIUM_GLYPHS: dict[str, Glyph] = {char: _from_columns(columns) for char, columns in _MEDIUM.items()}

FONTS: dict[str, tuple[dict[str, Glyph], int, int]] = {
    "small": (_SMALL_GLYPHS, 5, 1),
    "medium": (_MEDIUM_GLYPHS, 7, 1),
    "large": (_SMALL_GLYPHS, 5, 2),
    "wide": (_MEDIUM_GLYPHS, 7, 2),
    "huge": (_SMALL_GLYPHS, 5, 3),
}
"""Glyphs, height and enlargement of each size."""


def supported(text: str) -> bool:
    return all(char in _MEDIUM_GLYPHS for char in text)


def layout(text: str, font: str) -> tuple[int, int, list[tuple[int, int, int]]]:
    """Width, height and the squares (x, y, size) that make up a text."""
    glyphs, height, scale = FONTS[font]
    squares = []
    x = 0
    for char in text:
        width, pixels = glyphs[char]
        squares += [((x + px) * scale, py * scale, scale) for px, py in pixels]
        x += width + 1
    return max(0, x - 1) * scale, height * scale, squares
