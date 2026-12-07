import hashlib
import json

import pytest

from scripts import build_manifest
from scripts.build_manifest import CIRCUITPYTHON_REQUIREMENT, board_files, main
from scripts.build_manifest import build_manifest as build


def _tree(root, files):
    for path, content in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)


@pytest.fixture
def tree(tmp_path):
    _tree(
        tmp_path,
        {
            "code.py": b"print('code')\n",
            "boot.py": b"print('boot')\n",
            "matrix_apps/__init__.py": b"",
            "matrix_apps/core/scroll.py": b"scroll\n",
            "matrix_apps/apps/clock.py": b"clock\n",
            "matrix_apps/simulator/test_data.py": b"fixtures\n",
            "matrix_apps/core/__pycache__/scroll.cpython-312.pyc": b"\x00",
            "matrix_apps/core/._scroll.py": b"mac junk",
            "README.md": b"docs\n",
            "config.json": b"{}",
            "settings.toml": b"secret",
            "lib/adafruit_requests.mpy": b"lib",
            "fonts/font.pcf": b"font",
            "tests/test_x.py": b"test\n",
        },
    )
    return tmp_path


def test_the_board_files_are_the_two_entry_points_and_the_package_without_the_simulator(tree):
    assert board_files(tree) == [
        "boot.py",
        "code.py",
        "matrix_apps/__init__.py",
        "matrix_apps/apps/clock.py",
        "matrix_apps/core/scroll.py",
    ]


def test_the_owners_data_and_libraries_are_never_listed(tree):
    paths = board_files(tree)
    for owned in ("config.json", "settings.toml", "lib/adafruit_requests.mpy", "fonts/font.pcf"):
        assert owned not in paths


def test_cache_files_and_mac_resource_forks_are_left_out(tree):
    assert not [path for path in board_files(tree) if "__pycache__" in path or "/._" in path]


def test_hidden_files_are_left_out_whatever_their_name(tree):
    _tree(tree, {"matrix_apps/.DS_Store": b"x", "matrix_apps/core/.scroll.py.swp": b"x"})
    assert not [path for path in board_files(tree) if "/." in path]


def test_files_inside_hidden_directories_are_left_out(tree):
    _tree(tree, {"matrix_apps/.cache/x.py": b"x", "matrix_apps/core/.ipynb_checkpoints/y.py": b"y"})
    assert not [path for path in board_files(tree) if "/." in path]


def test_only_the_top_level_simulator_is_left_out(tree):
    _tree(tree, {"matrix_apps/apps/simulator/panel.py": b"a panel app\n", "matrix_apps/simulator.py": b"x"})
    paths = board_files(tree)
    assert "matrix_apps/apps/simulator/panel.py" in paths
    assert "matrix_apps/simulator.py" in paths
    assert "matrix_apps/simulator/test_data.py" not in paths


def test_a_symbolic_link_is_an_error_because_the_download_would_not_match_it(tree):
    (tree / "matrix_apps/core/link.py").symlink_to(tree / "matrix_apps/core/scroll.py")
    with pytest.raises(ValueError, match="symbolic link"):
        board_files(tree)


def test_a_symbolic_link_as_an_entry_point_is_an_error_too(tree):
    (tree / "code.py").rename(tree / "real_code.py")
    (tree / "code.py").symlink_to(tree / "real_code.py")
    with pytest.raises(ValueError, match="symbolic link"):
        board_files(tree)


def test_a_tree_without_the_package_is_an_error_not_a_manifest_of_two_files(tmp_path):
    _tree(tmp_path, {"code.py": b"x", "boot.py": b"x"})
    with pytest.raises(FileNotFoundError, match="matrix_apps"):
        board_files(tmp_path)


def test_binary_content_is_hashed_as_bytes(tree):
    _tree(tree, {"matrix_apps/core/blob.bin": b"\xff\xfe\x00\x80"})
    entry = next(f for f in build(tree, "v0.2.0")["files"] if f["path"] == "matrix_apps/core/blob.bin")
    assert entry["sha256"] == hashlib.sha256(b"\xff\xfe\x00\x80").hexdigest()


def test_a_missing_entry_point_is_an_error(tree):
    (tree / "boot.py").unlink()
    with pytest.raises(FileNotFoundError, match="boot.py"):
        board_files(tree)


def test_each_file_has_its_sha256_and_size(tree):
    manifest = build(tree, "v0.2.0")
    entry = next(f for f in manifest["files"] if f["path"] == "matrix_apps/core/scroll.py")
    assert entry == {"path": "matrix_apps/core/scroll.py", "sha256": hashlib.sha256(b"scroll\n").hexdigest(), "size": 7}


def test_the_manifest_names_the_version_and_the_circuitpython_it_needs(tree):
    manifest = build(tree, "v0.2.0")
    assert manifest["version"] == "v0.2.0"
    assert manifest["circuitpython"] == CIRCUITPYTHON_REQUIREMENT == ">=10.3"


def test_the_files_are_in_path_order_so_the_manifest_is_the_same_each_time(tree):
    paths = [f["path"] for f in build(tree, "v0.2.0")["files"]]
    assert paths == sorted(paths)
    assert build(tree, "v0.2.0") == build(tree, "v0.2.0")


@pytest.mark.parametrize("version", ["0.2.0", "v0.2", "v1.2.3-rc1", "", "latest", "v1.0.0\n"])
def test_a_version_that_is_not_a_release_tag_is_refused(tree, version):
    with pytest.raises(ValueError, match="version"):
        build(tree, version)


def test_main_writes_the_manifest_as_json_to_the_given_file(tree, tmp_path_factory):
    out = tmp_path_factory.mktemp("out") / "manifest.json"
    assert main(["v0.2.0", "--root", str(tree), "--output", str(out)]) == 0
    assert json.loads(out.read_text()) == build(tree, "v0.2.0")


def test_main_reports_an_unwritable_output_path_instead_of_a_traceback(tree, tmp_path, capsys):
    assert main(["v0.2.0", "--root", str(tree), "--output", str(tmp_path / "missing" / "manifest.json")]) == 2
    assert "build_manifest" in capsys.readouterr().err


def test_main_reports_a_tree_it_cannot_use_and_writes_nothing(tmp_path, capsys):
    out = tmp_path / "manifest.json"
    assert main(["v0.2.0", "--root", str(tmp_path), "--output", str(out)]) == 2
    assert "boot.py" in capsys.readouterr().err
    assert not out.exists()


def test_main_writes_the_file_with_unix_line_endings_and_a_final_newline(tree, tmp_path_factory):
    out = tmp_path_factory.mktemp("out") / "manifest.json"
    main(["v0.2.0", "--root", str(tree), "--output", str(out)])
    data = out.read_bytes()
    assert data.endswith(b"\n") and b"\r" not in data


def test_main_reports_a_bad_version_and_writes_nothing(tree, tmp_path_factory, capsys):
    out = tmp_path_factory.mktemp("out") / "manifest.json"
    assert main(["nonsense", "--root", str(tree), "--output", str(out)]) == 2
    assert "version" in capsys.readouterr().err
    assert not out.exists()


def test_the_real_repository_has_a_manifest_that_lists_the_entry_points_and_no_simulator():
    paths = [f["path"] for f in build_manifest.build_manifest(build_manifest.REPO_ROOT, "v0.0.0")["files"]]
    assert {"code.py", "boot.py", "matrix_apps/core/scroll.py"} <= set(paths)
    assert not [path for path in paths if "simulator" in path]
