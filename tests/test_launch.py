"""Starting other programs (PureRef, Notepad) with a clean environment, once per run."""

import pytest
import os
import sys

from wrf import launch

@pytest.fixture(autouse=True)
def _launching_is_tested_here(monkeypatch):
    monkeypatch.delenv("WRF_NO_OPEN", raising=False)  # (conftest switches opening off; these tests mock what would open)



def test_clean_env_removes_our_qt_and_python_variables_and_our_folders_from_path():
    install = os.path.abspath("C:/Apps/WeaponReferenceFinder")
    env = {
        "QT_PLUGIN_PATH": install + "/_internal/PySide6/plugins", "QT_QPA_PLATFORM_PLUGIN_PATH": install + "/_internal/PySide6/plugins/platforms",
        "PYTHONHOME": install, "PYTHONPATH": install, "PYSIDE_DISABLE_INTERNAL_QT_CONF": "1", "_PYI_APPLICATION_HOME_DIR": install, "_MEIPASS2": install,
        "PATH": os.pathsep.join([install + "/_internal", install + "/tools", "C:/Windows/System32", install, "C:/Tools"]),
        "USERNAME": "someone", "TEMP": "C:/Temp",
    }
    out = launch.clean_env(env, folders=[install])
    assert set(out) == {"PATH", "USERNAME", "TEMP"}
    assert out["PATH"].split(os.pathsep) == ["C:/Windows/System32", "C:/Tools"]
    assert env["QT_PLUGIN_PATH"]  # the caller's dictionary is untouched


def test_other_programs_are_started_with_the_clean_environment(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(launch.subprocess, "Popen", lambda cmd, **kw: seen.append((cmd, kw)))
    monkeypatch.setenv("QT_PLUGIN_PATH", "C:/ours")
    monkeypatch.setenv("PYTHONHOME", "C:/ours")
    monkeypatch.setattr(launch, "has_app_for", lambda p: True)
    monkeypatch.setattr(launch, "_last", {})
    board, text = tmp_path / "b.pur", tmp_path / "f.txt"
    board.write_bytes(b"x")
    text.write_text("x")
    assert launch.open_board(board) and launch.open_in_notepad(text)
    for cmd, kw in seen:
        assert "QT_PLUGIN_PATH" not in kw["env"] and "PYTHONHOME" not in kw["env"], cmd
    if sys.platform == "win32":
        assert seen[0][0][:4] == ["cmd.exe", "/c", "start", ""] and seen[1][0][0] == "notepad.exe"


def test_the_same_board_is_opened_once_per_run(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(launch.subprocess, "Popen", lambda cmd, **kw: seen.append(cmd))
    monkeypatch.setattr(launch, "has_app_for", lambda p: True)
    monkeypatch.setattr(launch, "_last", {})
    board = tmp_path / "b.pur"
    board.write_bytes(b"x")
    assert launch.open_board(board) and launch.open_board(board) and launch.open_board(board)
    assert len(seen) == 1 or sys.platform != "win32"


def test_no_app_for_the_file_type_or_no_file_means_false_not_an_error(tmp_path, monkeypatch):
    board = tmp_path / "b.pur"
    board.write_bytes(b"x")
    monkeypatch.setattr(launch, "has_app_for", lambda p: False)
    assert launch.open_board(board) is False
    assert launch.open_board(tmp_path / "missing.pur") is False
    assert launch.open_in_notepad(tmp_path / "missing.txt") is False
