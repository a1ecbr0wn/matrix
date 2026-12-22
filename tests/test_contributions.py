import pytest

from matrix_apps.core.contributions import MAX_CARRY, WEEKS, ContributionParser

NOISE = ' tabindex="0" data-ix="3" aria-selected="false" style="width: 10px" data-date="2025-11-16"'
TAIL = ' role="gridcell" data-view-component="true" class="ContributionCalendar-day"></td>'


def _cell(row, col, level, noise=NOISE):
    return '<td%s id="contribution-day-component-%d-%d" data-level="%s"%s' % (noise, row, col, level, TAIL)


def _page(cells, head="<table><tbody>", foot="</tbody></table>"):
    return head + "".join(cells) + foot


def _all_cells(levels):
    """Cells for a levels[row][col] matrix, in GitHub's row order. None means no cell."""
    return [
        _cell(row, col, level)
        for row, week_levels in enumerate(levels)
        for col, level in enumerate(week_levels)
        if level is not None
    ]


def _levels(columns=WEEKS):
    return [[(row * 3 + col) % 5 for col in range(columns)] for row in range(7)]


def _expected(levels):
    rows = []
    for week_levels in levels:
        digits = [("0" if level is None else str(level + 1)) for level in week_levels]
        rows.append("".join(digits).ljust(WEEKS, "0"))
    return rows


def _parse(page, size=None):
    parser = ContributionParser()
    if size is None:
        parser.feed(page)
    else:
        for start in range(0, len(page), size):
            parser.feed(page[start : start + size])
    return parser.rows()


def test_a_whole_page_gives_seven_rows_of_53_digits():
    rows = _parse(_page(_all_cells(_levels())))
    assert len(rows) == 7
    assert all(len(row) == WEEKS for row in rows)
    assert rows == _expected(_levels())


def test_levels_0_to_4_map_to_layer_digits_1_to_5():
    levels = [[0, 1, 2, 3, 4]] + [[0] * 5 for _ in range(6)]
    assert _parse(_page(_all_cells(levels)))[0].startswith("12345")


def test_cells_arrive_in_row_order_but_land_by_their_id():
    # GitHub lists the cells row by row, so the id, not the order, places each one; shuffle them to prove it.
    levels = _levels()
    cells = _all_cells(levels)
    shuffled = cells[::-1]
    assert _parse(_page(shuffled)) == _expected(levels)


def test_the_page_split_at_every_chunk_size_gives_the_same_rows():
    levels = [week_levels[:4] for week_levels in _levels()]
    page = _page(_all_cells(levels))
    expected = _parse(page)
    assert expected == _expected(levels)
    for size in range(1, len(page) + 1):
        assert _parse(page, size) == expected, size


def test_a_missing_cell_stays_zero():
    # Weeks 0 and 52 are partial: the first column starts mid-week and the newest ends mid-week.
    levels = _levels()
    for row in range(3):
        levels[row][0] = None
    for row in range(2, 7):
        levels[row][WEEKS - 1] = None
    rows = _parse(_page(_all_cells(levels)))
    assert rows == _expected(levels)
    assert rows[0][0] == "0"
    assert rows[6][WEEKS - 1] == "0"


def test_a_page_with_no_cells_is_an_error():
    with pytest.raises(ValueError):
        _parse("<html><body>Not Found</body></html>")


def test_an_empty_response_is_an_error():
    with pytest.raises(ValueError):
        ContributionParser().rows()


def test_a_page_cut_off_before_the_end_of_the_table_is_an_error():
    # The library ends an answer quietly when the connection closes early, so the page itself has to show it is whole.
    page = _page(_all_cells([week_levels[:4] for week_levels in _levels()]), foot="</table>")
    for length in range(page.index("data-level"), len(page)):
        with pytest.raises(ValueError):
            _parse(page[:length])


def test_a_cell_with_an_unusable_id_or_level_is_ignored():
    cells = [
        _cell(0, 0, 2),
        _cell(7, 0, 4),  # row out of range
        _cell(0, WEEKS, 4),  # column out of range
        _cell(1, 0, "x"),  # level not a digit 0-4
        _cell(2, 0, 5),  # level out of range
        '<td id="contribution-day-component-a-b" data-level="3"></td>',  # id not numbers
        '<td id="contribution-day-component-3" data-level="3"></td>',  # id without a column
        _cell(4, 0, 1),
    ]
    rows = _parse(_page(cells))
    assert rows[0][0] == "3"
    assert rows[4][0] == "2"
    assert [row[0] for row in rows[1:4]] == ["0", "0", "0"]
    assert rows[5][0] == rows[6][0] == "0"


def test_a_cell_without_a_level_does_not_swallow_the_next_cell():
    cells = ['<td id="contribution-day-component-0-0"></td>', _cell(0, 1, 3)]
    assert _parse(_page(cells))[0][:2] == "04"


def test_a_repeated_position_keeps_the_last_cell():
    rows = _parse(_page([_cell(0, 0, 1), _cell(0, 0, 3)]))
    assert rows[0][0] == "4"


def test_the_carry_over_buffer_stays_small_on_text_with_no_cells():
    parser = ContributionParser()
    for _ in range(200):
        parser.feed("x" * 1000)
    parser.feed(_page([_cell(0, 0, 1)]))
    assert parser.rows()[0][0] == "2"
    assert len(parser._carry) <= MAX_CARRY


def test_the_carry_over_buffer_is_bounded_for_a_cell_that_never_ends():
    parser = ContributionParser()
    parser.feed('<td id="contribution-day-component-0-0')
    for _ in range(100):
        parser.feed("y" * 500)
        assert len(parser._carry) <= MAX_CARRY
    parser.feed(_page([_cell(1, 1, 2)]))
    assert parser.rows()[1][1] == "3"


def test_bytes_are_accepted_and_a_multibyte_character_split_between_chunks_is_harmless():
    page = _page([_cell(0, 0, 1, noise=' title="café – 12 contributions"'), _cell(1, 0, 4)]).encode("utf-8")
    for size in range(1, len(page) + 1):
        parser = ContributionParser()
        for start in range(0, len(page), size):
            parser.feed(page[start : start + size])
        rows = parser.rows()
        assert (rows[0][0], rows[1][0]) == ("2", "5"), size


def _real_page(levels):
    """A page shaped like github.com's: the cells, then a tooltip tag per cell, then a legend with levels."""
    cells = []
    tooltips = []
    for row, week_levels in enumerate(levels):
        for col, level in enumerate(week_levels):
            cells.append(
                '<td tabindex="0" data-ix="%d" aria-describedby="contribution-graph-legend-level-%d" '
                'style="width: 11px" data-date="2025-11-16" id="contribution-day-component-%d-%d" '
                'data-level="%d" role="gridcell" class="ContributionCalendar-day"></td>' % (col, level, row, col, level)
            )
            tooltips.append(
                '<tool-tip style="pointer-events: none;" id="tooltip-%d-%d" for="contribution-day-component-%d-%d" '
                'popover="manual" data-type="label" class="sr-only">No contributions on November 16th.</tool-tip>'
                % (row, col, row, col)
            )
    legend = "".join(
        '<span aria-label="level" id="contribution-graph-legend-level-%d" data-level="%d"></span>' % (n, n)
        for n in range(5)
    )
    return "<table><tbody><tr>" + "".join(cells) + "</tr></tbody></table>" + "".join(tooltips) + legend + "<td></td>"


def test_tooltips_and_the_legend_after_the_cells_do_not_change_any_level():
    # The last tooltip has no marker after it, so the legend's first data-level="0" must not be read as its level.
    levels = [[4] * 3 for _ in range(7)]
    levels[6][2] = 3
    page = _real_page(levels)
    rows = _parse(page)
    assert rows == _expected(levels)
    assert rows[6][2] == "4"
    parser = ContributionParser()
    parser.feed(page)
    assert parser._cells == 21


def test_a_page_with_tooltips_and_a_legend_gives_the_same_rows_at_every_chunk_size():
    levels = [[(row + col) % 5 for col in range(3)] for row in range(7)]
    levels[6][2] = 3
    page = _real_page(levels)
    expected = _expected(levels)
    for size in list(range(1, 300)) + [1024, len(page)]:
        assert _parse(page, size) == expected, size
