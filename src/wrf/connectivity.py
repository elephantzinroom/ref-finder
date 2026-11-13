"""Is there an internet connection? (0.28, item 26) A run without one must say so plainly, instead of blaming the search engines or the name.

Two cheap questions, neither sends anything about the user:
  * Windows itself (wininet InternetGetConnectedState: no network traffic, instant);
  * one DNS lookup of a well-known name (a lookup only, no page is fetched).
The search's first real request is the confirmation when Windows says "connected": nothing extra is asked of the network then.
"""

from __future__ import annotations

from wrf import config

import os
import socket
import sys

PROBE_HOSTS = ("yandex.com", "www.bing.com", "web.archive.org")  # any one that resolves means the connection is there
DNS_SECONDS = config.CONNECTIVITY_DNS_SECONDS

NO_INTERNET = "No internet connection. Connect and try again."
LOST = "The internet connection was lost at {percent}%."
LOST_NO_PERCENT = "The internet connection was lost during the run."


class NoInternet(Exception):
    """The run cannot start (or has nothing to show) because there is no internet connection."""

    def __init__(self, *_) -> None:  # (the worker process sends it to the window pickled: Exception.args is passed back to __init__)
        super().__init__(NO_INTERNET)


def fake_offline() -> bool:
    """DEVELOPER-ONLY: WRF_FAKE_OFFLINE=1 makes the app see itself offline (the bar, the disabled Search button, the answer), whatever the network really is."""
    return os.environ.get("WRF_FAKE_OFFLINE") == "1"


def windows_online() -> bool | None:
    """What Windows says: True connected, False not connected, None unknown (another system, or the call failed)."""
    if fake_offline():
        return False
    if sys.platform != "win32":
        return None
    try:
        import ctypes

        flags = ctypes.c_ulong(0)
        return bool(ctypes.windll.wininet.InternetGetConnectedState(ctypes.byref(flags), 0))
    except Exception:
        return None


def dns_works(hosts=PROBE_HOSTS, seconds: float = DNS_SECONDS) -> bool:
    """True when one of the names resolves within `seconds` in total."""
    if fake_offline():
        return False
    old = socket.getdefaulttimeout()
    try:
        socket.setdefaulttimeout(seconds)
        for host in hosts:
            try:
                socket.getaddrinfo(host, 443)
                return True
            except OSError:
                continue
        return False
    finally:
        socket.setdefaulttimeout(old)


def offline_now() -> bool:
    """Confirmed offline: Windows does not say "connected", or no name resolves. (Used when requests keep failing, and before a run starts.)"""
    if windows_online() is False:
        return not dns_works()
    return not dns_works()


def check_start() -> None:
    """Before a real search: Windows offline AND no name resolves -> NoInternet. When Windows says connected nothing more is done here."""
    if windows_online() is False and not dns_works():
        raise NoInternet()


def lost_text(percent: int | None) -> str:
    return LOST.format(percent=percent) if percent is not None else LOST_NO_PERCENT
