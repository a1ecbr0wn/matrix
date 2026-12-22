# The page is scanned as bytes, so a multi-byte character split between two chunks needs no decoding.
MARKER = b"contribution-day-component-"
LEVEL = b'data-level="'
# Comes after every cell, so a page without it was cut off.
TABLE_END = b"</table>"

WEEKS = 53
DAYS = 7

# Longest run of unfinished text carried from one chunk to the next. A real cell is under 400 characters,
# so anything longer is not a cell and is dropped, which keeps the buffer bounded on a page of any shape.
MAX_CARRY = 1024


class ContributionParser:
    """Reads the contribution table of a GitHub profile out of the page, one chunk at a time.

    The page (github.com/users/<name>/contributions) is about 220 KB, so the app streams it into feed()
    and only the 7 by 53 levels are kept. Each day is a cell whose id ends in "<weekday>-<week>"
    (weekday 0 for Sunday, week 0 for the oldest) and which carries data-level="0".."4". The cells come in
    weekday order, so the id, not the order, places each one. A level is taken only from the same tag as
    the cell's id; the tooltip tags that repeat the id, and the legend, are ignored. The page is scanned
    with bytes.find because CircuitPython builds do not all have `re`.
    """

    def __init__(self):
        self._carry = b""
        self._rows = [["0"] * WEEKS for _ in range(DAYS)]
        self._cells = 0
        self._complete = False

    def feed(self, chunk):
        """Take the next chunk of the page (bytes, or a str, which is encoded), storing every cell completed by it.

        Text from the start of an unfinished cell onward is carried into the next chunk. A carry longer
        than MAX_CARRY is dropped, so the buffer stays bounded.
        """
        if isinstance(chunk, str):
            chunk = chunk.encode("utf-8")
        buf = self._carry + chunk
        if buf.find(TABLE_END) >= 0:
            self._complete = True
        pos = 0
        while True:
            start = buf.find(MARKER, pos)
            if start < 0:
                # No marker: keep only what could be the first part of one that continues in the next chunk.
                pos = max(pos, len(buf) - len(MARKER) + 1)
                break
            id_end = buf.find(b'"', start)
            if id_end < 0:
                pos = start
                break
            # A cell's level sits in the same tag as its id. The page also names each cell in a tooltip
            # tag and has a legend with levels of its own, so a level past the end of the tag is not this cell's.
            tag_end = buf.find(b">", id_end)
            level = buf.find(LEVEL, id_end)
            if level >= 0 and (tag_end < 0 or level < tag_end):
                digit_at = level + len(LEVEL)
                if digit_at >= len(buf):
                    pos = start
                    break
                self._store(buf[start + len(MARKER) : id_end], buf[digit_at : digit_at + 1])
                pos = digit_at
            elif tag_end >= 0:
                # This tag has no level of its own (a tooltip, say): go on past it.
                pos = tag_end
            else:
                # The tag has not finished arriving.
                pos = start
                break
        self._carry = buf[pos:]
        if len(self._carry) > MAX_CARRY:
            self._carry = b""

    def _store(self, ident, digit):
        """Record one cell from its "<weekday>-<week>" id and level digit, ignoring any that are unusable."""
        if digit not in b"01234":
            return
        try:
            parts = ident.decode("utf-8").split("-")
            if len(parts) != 2:
                return
            row = int(parts[0])
            col = int(parts[1])
        except ValueError:  # includes UnicodeError
            return
        if 0 <= row < DAYS and 0 <= col < WEEKS:
            self._rows[row][col] = str(int(digit) + 1)
            self._cells += 1

    def rows(self):
        """Return the 7 weekday rows (Sunday first) as strings of 53 layer digits, the oldest week first.

        Level n is the layer digit n + 1; a day with no cell is "0", which is not drawn. Raises ValueError
        if no cell was found, which means the page was not a contribution table, or if the end of the table was not,
        which means the connection closed before the whole page arrived.
        """
        if self._cells == 0:
            raise ValueError("no contribution cells in the page")
        if not self._complete:
            raise ValueError("the page was cut off")
        return ["".join(row) for row in self._rows]
