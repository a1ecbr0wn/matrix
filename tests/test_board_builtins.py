"""The board's code uses only the str methods CircuitPython has, which the desktop's Python cannot show by running it."""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
# The str methods CPython has and CircuitPython 10 does not (the str method table in its py/objstr.c).
MISSING = {
    "capitalize",
    "casefold",
    "expandtabs",
    "format_map",
    "isalnum",
    "isascii",
    "isdecimal",
    "isidentifier",
    "isnumeric",
    "isprintable",
    "istitle",
    "ljust",
    "maketrans",
    "removeprefix",
    "removesuffix",
    "rjust",
    "swapcase",
    "title",
    "translate",
    "zfill",
}
BOARD_FILES = [ROOT / "code.py", ROOT / "boot.py", ROOT / "recovery.py"] + [
    path for path in sorted((ROOT / "matrix_apps").rglob("*.py")) if "simulator" not in path.parts
]


def _missing_calls(source):
    return [
        (node.lineno, node.func.attr)
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in MISSING
    ]


@pytest.mark.parametrize("path", BOARD_FILES, ids=lambda path: str(path.relative_to(ROOT)))
def test_no_board_file_calls_a_str_method_the_board_does_not_have(path):
    assert _missing_calls(path.read_text()) == []


def test_the_check_finds_such_a_call():
    assert _missing_calls("x = 1\nany(char.isalnum() for char in text)") == [(2, "isalnum")]
