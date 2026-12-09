import re
import string

import pytest

from matrix_apps.simulator.pixel_font import (
    FONT_FILES,
    FONTS_DIR,
    glyph_advance,
    glyph_dimensions,
    glyph_pixels,
    load_bdf,
)

TINY_BDF = """STARTFONT 2.1
FONT tiny
SIZE 4 75 75
FONTBOUNDINGBOX 3 4 0 0
STARTPROPERTIES 3
FONT_ASCENT 4
FONT_DESCENT 0
DEFAULT_CHAR 63
ENDPROPERTIES
CHARS 3
STARTCHAR blank
ENCODING 32
SWIDTH 750 0
DWIDTH 5 0
BBX 3 4 0 0
BITMAP
00
00
00
00
ENDCHAR
STARTCHAR question
ENCODING 63
SWIDTH 750 0
DWIDTH 5 0
BBX 3 4 0 0
BITMAP
E0
20
40
00
ENDCHAR
STARTCHAR a
ENCODING 97
SWIDTH 750 0
DWIDTH 5 0
BBX 3 4 0 0
BITMAP
40
A0
E0
A0
ENDCHAR
ENDFONT
"""


def _load(tmp_path, glyphs, header="DEFAULT_CHAR 63\n", box="3 4 0 0"):
    """Load a font built from raw STARTCHAR..ENDCHAR blocks, so a test can break one rule at a time."""
    path = tmp_path / "font.bdf"
    path.write_text(
        "STARTFONT 2.1\nFONTBOUNDINGBOX %s\nSTARTPROPERTIES 1\n%sENDPROPERTIES\nCHARS 1\n%sENDFONT\n"
        % (box, header, glyphs),
        encoding="utf-8",
    )
    return load_bdf(path)


def _char(encoding, rows, bbx="3 4 0 0", dwidth=5, encoding_line=None):
    return "STARTCHAR c\n%s\nDWIDTH %d 0\nBBX %s\nBITMAP\n%s\nENDCHAR\n" % (
        encoding_line or "ENCODING %d" % encoding,
        dwidth,
        bbx,
        "\n".join(rows),
    )


def _pixels(char, size):
    return sorted(glyph_pixels(char, size))


def _grid(char, size):
    """The glyph as rows of '#'/'.' so a failure shows the shape."""
    width, height = glyph_dimensions(size)
    lit = set(glyph_pixels(char, size))
    return ["".join("#" if (col, row) in lit else "." for col in range(width)) for row in range(height)]


@pytest.fixture
def tiny_font(tmp_path):
    path = tmp_path / "tiny.bdf"
    path.write_text(TINY_BDF)
    return load_bdf(path)


def test_loader_reads_the_cell_size_from_the_font_bounding_box(tiny_font):
    assert (tiny_font.width, tiny_font.height) == (3, 4)


def test_loader_decodes_hex_rows_left_aligned_to_the_glyph_width(tiny_font):
    assert tiny_font.glyphs[ord("a")] == ["010", "101", "111", "101"]


def test_loader_reads_the_advance_from_dwidth(tiny_font):
    assert tiny_font.default_char == ord("?")
    assert tiny_font.advance == 5


def test_loader_places_a_smaller_glyph_in_the_cell_by_its_own_offsets(tmp_path):
    # A 2x2 glyph one column right of and one row above the baseline origin of a 3x4 cell.
    font = _load(tmp_path, _char(97, ["C0", "C0"], bbx="2 2 1 1"))
    assert font.glyphs[97] == ["000", "011", "011", "000"]


def test_loader_clips_a_glyph_that_overhangs_the_cell(tmp_path):
    # 4 wide, 2 tall, its bottom row three above the baseline: the top row and fourth column fall outside the cell.
    font = _load(tmp_path, _char(97, ["F0", "A0"], bbx="4 2 0 3"))
    assert font.glyphs[97] == ["101", "000", "000", "000"]


def test_loader_clips_a_glyph_below_and_left_of_the_origin(tmp_path):
    # Offsets of -1: the leftmost column and the bottom row fall outside the cell.
    font = _load(tmp_path, _char(97, ["E0", "A0", "40", "E0"], bbx="3 4 -1 -1"))
    assert font.glyphs[97] == ["000", "110", "010", "100"]


def test_loader_skips_unencoded_glyphs(tmp_path):
    font = _load(tmp_path, _char(0, ["E0"] * 4, encoding_line="ENCODING -1 7") + _char(97, ["E0"] * 4))
    assert sorted(font.glyphs) == [97]


def test_loader_ignores_blank_lines(tmp_path):
    font = _load(tmp_path, _char(97, ["E0", "", "A0", "40", "", "E0"]).replace("STARTCHAR c", "\nSTARTCHAR c"))
    assert font.glyphs[97] == ["111", "101", "010", "111"]


def test_loader_has_no_default_character_when_it_is_missing_and_takes_the_advance_from_the_glyphs(tmp_path):
    font = _load(tmp_path, _char(97, ["E0"] * 4, dwidth=4), header="DEFAULT_CHAR 63\n")
    assert font.default_char is None
    assert font.advance == 4


def test_loader_rejects_glyphs_with_different_advances(tmp_path):
    glyphs = _char(97, ["E0"] * 4, dwidth=4) + _char(98, ["E0"] * 4, dwidth=5)
    with pytest.raises(ValueError, match="advance"):
        _load(tmp_path, glyphs)


def test_loader_reads_hex_rows_wider_than_eight_bits(tmp_path):
    font = _load(tmp_path, _char(97, ["FFF0"] * 4, bbx="12 4 0 0"), box="12 4 0 0")
    assert font.glyphs[97] == ["111111111111"] * 4


@pytest.mark.parametrize(
    "glyphs, message",
    [
        (_char(97, ["E0"] * 3), "fewer rows"),
        (_char(97, ["E0"] * 4) + _char(97, ["A0"] * 4), "repeated"),
        (_char(97, ["ZZ"] * 4), "invalid literal"),
        (_char(97, ["E0"] * 4).replace("ENDCHAR\n", "") + _char(98, ["E0"] * 4), "ENDCHAR"),
    ],
)
def test_loader_rejects_a_malformed_glyph_naming_the_line(tmp_path, glyphs, message):
    with pytest.raises(ValueError, match=message) as error:
        _load(tmp_path, glyphs)
    assert "font.bdf:" in str(error.value)


def test_loader_rejects_a_glyph_before_the_bounding_box(tmp_path):
    path = tmp_path / "font.bdf"
    path.write_text("STARTFONT 2.1\n" + _char(97, ["E0"] * 4) + "ENDFONT\n", encoding="utf-8")
    with pytest.raises(ValueError, match="before FONTBOUNDINGBOX"):
        load_bdf(path)


def test_loader_rejects_a_font_without_glyphs(tmp_path):
    with pytest.raises(ValueError):
        _load(tmp_path, "")


def test_large_font_draws_the_expected_shape():
    assert _grid("A", "large") == [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"]


def test_small_font_draws_the_expected_shape():
    assert _grid("D", "small") == ["##.", "#.#", "#.#", "#.#", "##."]


def test_unknown_size_is_rejected():
    with pytest.raises(KeyError):
        glyph_advance("medium")


def test_cell_sizes():
    assert glyph_dimensions("small") == (3, 5)
    assert glyph_dimensions("large") == (5, 7)


def test_advance_leaves_one_blank_column_between_characters():
    assert glyph_advance("small") == 4
    assert glyph_advance("large") == 6


@pytest.mark.parametrize("size", ["small", "large"])
def test_lowercase_letters_draw_the_uppercase_shapes(size):
    for upper in string.ascii_uppercase:
        assert _pixels(upper.lower(), size) == _pixels(upper, size)


@pytest.mark.parametrize("size", ["small", "large"])
def test_unknown_and_space_characters_draw_blank(size):
    assert _pixels(" ", size) == []
    assert _pixels("é", size) == []
    assert _pixels("’", size) == []


@pytest.mark.parametrize("size", ["small", "large"])
def test_every_printable_ascii_character_has_a_glyph(size):
    # The board's Label drops characters the font lacks, shifting text the simulator draws as blank cells.
    for code in range(ord("!"), ord("~") + 1):
        assert _pixels(chr(code), size), repr(chr(code))


@pytest.mark.parametrize("size", ["small", "large"])
def test_baseline_punctuation_reaches_the_bottom_row_like_capitals(size):
    # Capitals sit on the bottom row, so these must reach it too or they look like they float above the line.
    _, height = glyph_dimensions(size)
    for char in ".,;!?_":
        assert max(row for _, row in glyph_pixels(char, size)) == height - 1, repr(char)


def test_large_colon_dots_line_up_with_the_semicolon():
    # The colon is the semicolon without its bottom-row tail, so both marks sit on the same grid columns.
    assert _grid(":", "large") == [".....", ".....", "..#..", ".....", ".....", "..#..", "....."]
    assert _pixels(":", "large") == [pixel for pixel in _pixels(";", "large") if pixel[1] != 6]


def test_small_m_has_the_shortened_middle_stroke():
    # Deliberately redrawn: the middle stroke is one pixel tall (it was two). Lowercase m follows the capital.
    assert _grid("M", "small") == ["#.#", "###", "#.#", "#.#", "#.#"]
    assert _grid("m", "small") == _grid("M", "small")


@pytest.mark.parametrize("size", FONT_FILES)
def test_committed_font_files_are_well_formed(size):
    font = load_bdf(FONTS_DIR / FONT_FILES[size])
    assert (font.width, font.height) == glyph_dimensions(size)
    assert font.default_char in font.glyphs
    assert font.declared_chars == len(font.glyphs)
    assert all(len(rows) == font.height for rows in font.glyphs.values())


@pytest.mark.parametrize("size", FONT_FILES)
def test_committed_font_files_follow_the_format_the_board_loader_expects(size):
    # Checked on the raw text: the desktop loader tolerates things adafruit_bitmap_font does not.
    text = (FONTS_DIR / FONT_FILES[size]).read_text()
    font = load_bdf(FONTS_DIR / FONT_FILES[size])
    assert text.startswith("STARTFONT 2.1\n")
    assert text.endswith("ENDFONT\n")
    codes = []
    for block in text.split("STARTCHAR ")[1:]:
        name = block.partition("\n")[0]
        code = int(re.search(r"^ENCODING (\d+)$", block, re.MULTILINE).group(1))
        codes.append(code)
        assert name == f"uni{code:04X}"
        assert re.search(rf"^DWIDTH {font.width + 1} 0$", block, re.MULTILINE), name
        assert re.search(rf"^BBX {font.width} {font.height} 0 0$", block, re.MULTILINE), name
        rows = block.split("BITMAP\n")[1].split("\nENDCHAR")[0].split("\n")
        for row in rows:
            assert re.fullmatch(r"[0-9A-F]{2}", row), (name, row)
            assert int(row, 16) & (0xFF >> font.width) == 0, (name, row)  # no bits past the glyph width
    assert codes == sorted(set(codes))


@pytest.mark.parametrize("size", ["small", "large"])
def test_digits_capitals_and_punctuation_are_all_different_shapes(size):
    # Lowercase letters repeat the capitals on purpose; other characters need distinct shapes to stay readable.
    shapes = {}
    for code in range(ord("!"), ord("~") + 1):
        char = chr(code)
        if not char.islower():
            shapes.setdefault(tuple(sorted(glyph_pixels(char, size))), []).append(char)
    assert [chars for chars in shapes.values() if len(chars) > 1] == []
