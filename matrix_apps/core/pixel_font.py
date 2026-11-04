"""Bitmap fonts for the desktop simulator, read from the BDF files the board loads (fonts/*.bdf).

The simulator draws text as lit LED dots from these glyphs, so it shows the same letter shapes and
character spacing as the board. Only the simulator uses this module; it is not imported on the board.
"""

from functools import cache
from pathlib import Path

FONTS_DIR = Path(__file__).resolve().parents[2] / "fonts"
FONT_FILES = {"small": "3x5.bdf", "large": "5x7.bdf"}


class BdfFont:
    """The parts of a BDF font the simulator needs.

    glyphs maps a codepoint to its rows, each a string of "0"/"1" as wide as the font's cell
    (FONTBOUNDINGBOX), with the glyph placed in the cell by its own BBX offsets.
    advance is the DWIDTH every glyph shares; the simulator lays text out on one fixed advance.
    default_char is the codepoint drawn for a missing character, or None if the font has no usable one.
    """

    def __init__(self):
        self.width = 0
        self.height = 0
        self.advance = 0
        self.default_char = None
        self.declared_chars = 0
        self.glyphs = {}


def _bits(hex_row, width):
    """Expand a BDF hex row to a "0"/"1" string, dropping the padding past the glyph's width."""
    return bin(int(hex_row, 16))[2:].zfill(len(hex_row) * 4)[:width]


def _cell_rows(hex_rows, bbx, box):
    """Place a glyph's bitmap in the font's cell: bbx and box are (width, height, x offset, y offset).

    BDF offsets are from the baseline origin with y pointing up, so the glyph's top row lands at cell row
    cell_height + cell_y - (y + height), and its left column at cell column x - cell_x. Pixels outside the cell
    are clipped.
    """
    cell_width, cell_height, cell_x, cell_y = box
    width, height, x, y = bbx
    rows = ["0" * cell_width] * cell_height
    left = x - cell_x
    top = cell_height + cell_y - (y + height)
    for index, hex_row in enumerate(hex_rows[:height]):
        if 0 <= top + index < cell_height:
            bits = _bits(hex_row, width)
            padded = "0" * left + bits if left >= 0 else bits[-left:]
            rows[top + index] = padded[:cell_width].ljust(cell_width, "0")
    return rows


def load_bdf(path):
    """Parse a BDF file into a BdfFont.

    Unencoded glyphs (ENCODING -1) are skipped. The advance is the DWIDTH of the default character's glyph, or of
    the lowest encoded glyph when the font has no usable default character.

    Raises ValueError, naming the file and line where it can, for a malformed line, a glyph before FONTBOUNDINGBOX,
    a STARTCHAR before the previous glyph's ENDCHAR, a bitmap with fewer rows than its BBX height, a repeated
    ENCODING, a font with no FONTBOUNDINGBOX or no glyphs, or glyphs that do not all share one DWIDTH.
    """
    font = BdfFont()
    box = None
    advances = {}
    glyph = None  # the STARTCHAR block being read; "rows" is None until its BITMAP line
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        keyword, _, rest = line.partition(" ")
        try:
            if keyword == "STARTCHAR" and glyph is not None:
                raise ValueError("STARTCHAR before the previous glyph's ENDCHAR")
            if glyph is not None and glyph["rows"] is not None and keyword != "ENDCHAR":
                glyph["rows"].append(line)
            elif keyword == "FONTBOUNDINGBOX":
                box = tuple(int(value) for value in rest.split()[:4])
                font.width, font.height = box[:2]
            elif keyword == "DEFAULT_CHAR":
                font.default_char = int(rest)
            elif keyword == "CHARS":
                font.declared_chars = int(rest)
            elif keyword == "STARTCHAR":
                if box is None:
                    raise ValueError("glyph before FONTBOUNDINGBOX")
                glyph = {"encoding": None, "advance": None, "bbx": None, "rows": None}
            elif glyph is None:
                continue
            elif keyword == "ENCODING":
                glyph["encoding"] = int(rest.split()[0])  # "-1 n" marks an unencoded glyph
            elif keyword == "DWIDTH":
                glyph["advance"] = int(rest.split()[0])
            elif keyword == "BBX":
                glyph["bbx"] = tuple(int(value) for value in rest.split()[:4])
            elif keyword == "BITMAP":
                glyph["rows"] = []
            elif keyword == "ENDCHAR":
                encoding = glyph["encoding"]
                if encoding is not None and encoding >= 0:
                    bbx = glyph["bbx"] or box
                    if len(glyph["rows"] or []) < bbx[1]:
                        raise ValueError("bitmap has fewer rows than the BBX height")
                    if encoding in font.glyphs:
                        raise ValueError("ENCODING %d is repeated" % encoding)
                    font.glyphs[encoding] = _cell_rows(glyph["rows"], bbx, box)
                    advances[encoding] = glyph["advance"] if glyph["advance"] is not None else box[0]
                glyph = None
        except (ValueError, IndexError) as error:
            raise ValueError("%s:%d: %s: %r" % (path, number, error, line)) from error
    if box is None or not font.glyphs:
        raise ValueError("%s: no FONTBOUNDINGBOX or no glyphs" % path)
    if font.default_char not in font.glyphs:
        font.default_char = None
    reference = font.default_char if font.default_char is not None else min(advances)
    font.advance = advances[reference]
    mixed = sorted(code for code, advance in advances.items() if advance != font.advance)
    if mixed:
        raise ValueError("%s: glyphs %s do not share the advance %d" % (path, mixed, font.advance))
    return font


@cache
def _font(size):
    """Load the BdfFont for a size, "small" (3x5) or "large" (5x7), on first use; any other size raises KeyError."""
    return load_bdf(FONTS_DIR / FONT_FILES[size])


def glyph_pixels(char, size="large"):
    """Yield (col, row) for each lit pixel of char's glyph.

    A character the font lacks draws as the default character, a blank space in the committed fonts.
    """
    font = _font(size)
    rows = font.glyphs.get(ord(char), font.glyphs.get(font.default_char, ()))
    for row, bits in enumerate(rows):
        for col, bit in enumerate(bits):
            if bit == "1":
                yield col, row


def glyph_dimensions(size):
    """The glyph cell (width, height) in pixels."""
    font = _font(size)
    return font.width, font.height


def glyph_advance(size):
    """Pixels from one character's left edge to the next, the DWIDTH shared by the font's glyphs."""
    return _font(size).advance
