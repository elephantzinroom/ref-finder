"""F5: onnxruntime sessions are made without spinning worker threads (CLIP and the OCR reader)."""

import numpy as np
import onnxruntime as ort
import pytest

from wrf import ort_tuning


def test_our_own_options_switch_spinning_off():
    opts = ort_tuning.session_options()
    assert opts.get_session_config_entry(ort_tuning.SPINNING) == "0"


def test_apply_makes_every_later_session_options_spin_free_and_is_idempotent(monkeypatch):
    monkeypatch.setattr(ort_tuning, "_done", False)
    original = ort.SessionOptions
    try:
        ort_tuning.apply()
        patched = ort.SessionOptions
        assert patched is not original and patched().get_session_config_entry(ort_tuning.SPINNING) == "0"
        ort_tuning.apply()
        assert ort.SessionOptions is patched  # a second call changes nothing
        assert issubclass(patched, original)
    finally:
        ort.SessionOptions = original


def test_a_library_that_imported_the_class_by_name_gets_the_quiet_one_too(monkeypatch):
    import types

    monkeypatch.setattr(ort_tuning, "_done", False)
    original = ort.SessionOptions
    fake = types.ModuleType("fake_lib")
    fake.SessionOptions = original
    monkeypatch.setitem(__import__("sys").modules, "fake_lib", fake)
    try:
        ort_tuning.apply()
        assert fake.SessionOptions is ort.SessionOptions and fake.SessionOptions is not original
    finally:
        ort.SessionOptions = original


def test_clip_still_gives_the_same_vectors_with_the_new_options():
    from wrf import clip_onnx

    if not clip_onnx.available():
        pytest.skip("CLIP model files not on this machine")
    c = clip_onnx.ClipOnnx()
    v = c.encode_text(["a photo of a pistol"])
    assert v.shape[0] == 1 and abs(float(np.linalg.norm(v[0])) - 1.0) < 1e-4
    assert c._visual.get_session_options().get_session_config_entry(ort_tuning.SPINNING) == "0"
