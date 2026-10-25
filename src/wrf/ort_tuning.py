"""onnxruntime settings shared by CLIP (clip_onnx.py) and the text reader (ocr_games.py): NO spinning worker threads (F5).

By default onnxruntime's worker threads busy-wait between operations. With the whole PC in use (a browser, a video call) they steal each other's time:
reading 16 pictures took 62 s instead of 8 s, CLIP scoring a third longer, and the same run could take 200 or 540 s. Switching spinning off gave
bit-identical CLIP embeddings and identical OCR text.
"""

from __future__ import annotations

import sys

SPINNING = "session.intra_op.allow_spinning"
_done = False


def session_options():
    """SessionOptions for our own sessions (CLIP)."""
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.log_severity_level = 3
    opts.add_session_config_entry(SPINNING, "0")
    return opts


def apply() -> None:
    """Make EVERY session created afterwards (also the ones a library such as RapidOCR makes) spin-free. Idempotent; call before such a library is used."""
    global _done
    import onnxruntime as ort

    if _done:
        return
    original = ort.SessionOptions

    class QuietOptions(original):
        def __init__(self):
            super().__init__()
            self.add_session_config_entry(SPINNING, "0")

    ort.SessionOptions = QuietOptions
    for module in list(sys.modules.values()):  # a library that already did `from onnxruntime import SessionOptions`
        if getattr(module, "SessionOptions", None) is original:
            module.SessionOptions = QuietOptions
    _done = True
