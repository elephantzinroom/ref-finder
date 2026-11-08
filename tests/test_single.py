"""One running copy at a time: the lock file, the command line message, and the window being raised by a second launch."""

import subprocess
import sys
import time

from wrf import __main__ as cli
from wrf import single


def test_a_second_lock_on_the_same_file_is_refused_until_the_first_is_released(tmp_path):
    first, second = single.InstanceLock(tmp_path / "i.lock"), single.InstanceLock(tmp_path / "i.lock")
    assert first.acquire() and not second.acquire()
    first.release()
    assert second.acquire()
    second.release()


def test_the_lock_works_as_a_context_manager_and_survives_a_missing_folder(tmp_path):
    with single.InstanceLock(tmp_path / "new" / "folder" / "i.lock") as lock:
        assert lock.held and lock._fh is not None
    assert lock._fh is None


def test_the_command_line_says_so_and_exits_when_the_program_is_already_running(capsys):
    with single.InstanceLock() as running:  # the lock file of this test's own data folder
        assert running.held
        code = cli.main(["Glock 17", "--provider", "fixtures"])
    out = capsys.readouterr().out
    assert code == 1 and "Weapon Reference Finder is already running" in out


def test_the_command_line_releases_the_lock_when_it_ends(tmp_path):
    cli.main(["Glock 17", "--provider", "fixtures", "--board", "5"])
    again = single.InstanceLock()
    assert again.acquire()
    again.release()


def test_a_second_launch_brings_the_running_window_to_the_front(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from wrf import ui, ui_single

    app = QApplication.instance() or QApplication([])
    window = ui.MainWindow(runner=lambda *a: None, open_board=lambda p: True, settings_path=tmp_path / "s.json")
    monkeypatch.setattr(single, "PIPE_NAME", f"WRF-test-{time.time_ns()}")
    raised = []
    monkeypatch.setattr(ui_single, "bring_to_front", lambda w: raised.append(w))
    listener = ui_single.Listener(window)
    assert listener.listening
    import threading

    answered = []
    threading.Thread(target=lambda: answered.append(ui_single.raise_running_window(3000))).start()
    deadline = time.time() + 10
    while time.time() < deadline and not (raised and answered):
        app.processEvents()
        time.sleep(0.02)
    assert answered == [True] and raised and raised[0] is window


def test_with_no_window_listening_the_second_launch_finds_nobody(monkeypatch):
    from PySide6.QtCore import QCoreApplication

    from wrf import ui_single

    QCoreApplication.instance() or QCoreApplication([])
    monkeypatch.setattr(single, "PIPE_NAME", f"WRF-nobody-{time.time_ns()}")
    assert ui_single.raise_running_window(300) is False


def test_a_killed_copy_never_blocks_the_next_start(tmp_path):
    lock_file = tmp_path / "i.lock"
    code = ("import sys, time; from pathlib import Path; from wrf import single; l = single.InstanceLock(Path(sys.argv[1])); "
            "print(l.acquire(), flush=True); time.sleep(60)")
    child = subprocess.Popen([sys.executable, "-c", code, str(lock_file)], stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == "True"
        assert not single.InstanceLock(lock_file).acquire()  # alive: refused
    finally:
        child.kill()
        child.wait()
    again = single.InstanceLock(lock_file)
    assert lock_file.exists() and again.acquire()
    again.release()


def test_a_lock_still_held_by_a_leftover_handle_is_stale_when_its_process_is_dead(tmp_path):
    lock_file = tmp_path / "i.lock"
    leftover = single.InstanceLock(lock_file)  # stands for a child that kept the file open after the window was killed
    assert leftover.acquire()
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    leftover._fh.seek(single.PID_AT)
    leftover._fh.write(str(dead.pid).encode().ljust(16, b"\x00"))
    leftover._fh.flush()
    new = single.InstanceLock(lock_file)
    assert new.acquire() and single.holder_pid(lock_file) == __import__("os").getpid()
    new.release()
    leftover.release()
