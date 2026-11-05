"""A Windows Job Object with "kill on close" (0.21.2): the worker process and every helper it starts (the picture-check processes) live in one job. When the job's handle is closed - the
supervisor lets go of it, the window is closed, the program is killed or crashes - Windows ends every process in the job. Nothing can be left running in the background.
Elsewhere (no Windows) it does nothing.

    job = Job()          job.add(process.pid)          job.close()   # ends everything still in it
"""

from __future__ import annotations

import sys

JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
PROCESS_SET_QUOTA, PROCESS_TERMINATE = 0x0100, 0x0001


class Job:
    def __init__(self) -> None:
        self.handle = None
        if sys.platform != "win32":
            return
        try:
            import ctypes
            from ctypes import wintypes

            class Basic(ctypes.Structure):
                _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD), ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                            ("SchedulingClass", wintypes.DWORD)]

            class IoCounters(ctypes.Structure):
                _fields_ = [(n, ctypes.c_uint64) for n in ("a", "b", "c", "d", "e", "f")]

            class Extended(ctypes.Structure):
                _fields_ = [("Basic", Basic), ("Io", IoCounters), ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                            ("PeakJobMemoryUsed", ctypes.c_size_t)]

            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CreateJobObjectW.restype = wintypes.HANDLE
            k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
            k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
            k32.OpenProcess.restype = wintypes.HANDLE
            k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
            k32.CloseHandle.argtypes = [wintypes.HANDLE]
            self._k32 = k32
            handle = k32.CreateJobObjectW(None, None)
            info = Extended()
            info.Basic.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if handle and k32.SetInformationJobObject(handle, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info)):
                self.handle = handle
            elif handle:
                k32.CloseHandle(handle)
        except Exception:
            self.handle = None

    def add(self, pid: int) -> bool:
        """Put a process (and from now on its children) in the job. False when that did not work (the run goes on without it)."""
        if self.handle is None:
            return False
        try:
            h = self._k32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, False, pid)
            if not h:
                return False
            try:
                return bool(self._k32.AssignProcessToJobObject(self.handle, h))
            finally:
                self._k32.CloseHandle(h)
        except Exception:
            return False

    def __del__(self) -> None:
        self.close()

    def close(self) -> None:
        """Let go of the job: Windows ends every process still in it."""
        if self.handle is not None:
            try:
                self._k32.CloseHandle(self.handle)
            except Exception:
                pass
            self.handle = None
