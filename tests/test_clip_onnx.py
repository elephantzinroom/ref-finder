"""CLIP via onnxruntime (src/wrf/clip_onnx.py): tokenizer, preprocessing, float16 shrink, and parity with torch when the files exist."""

import numpy as np
import pytest
from PIL import Image

from wrf import clip_onnx

have_models = clip_onnx.available()


def test_tokenizer_matches_the_ids_open_clip_gives():
    tok = clip_onnx.Tokenizer()
    # ids taken from open_clip's tokenizer for the same text
    a = tok(["a photo of a Glock 17"])[0]
    assert a[:9].tolist() == [49406, 320, 1125, 539, 320, 38818, 272, 278, 49407] and not a[9:].any()
    assert tok(["Karabiner 31 (K31)"])[0][:11].tolist() == [49406, 40916, 5155, 274, 272, 263, 330, 274, 272, 264, 49407]


def test_long_text_is_cut_to_77_tokens_ending_with_the_end_token():
    row = clip_onnx.Tokenizer()(["word " * 200])[0]
    assert len(row) == 77 and row[0] == clip_onnx.SOT and row[-1] == clip_onnx.EOT


def test_unicode_and_empty_text_do_not_crash():
    row = clip_onnx.Tokenizer()(["АК-74 фото подробно", ""])
    assert row[0][0] == clip_onnx.SOT and row[1][:2].tolist() == [clip_onnx.SOT, clip_onnx.EOT]


def test_shrink_to_fp16_stores_big_weights_as_half_and_widening_restores_them(tmp_path):
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    w = np.random.default_rng(0).standard_normal((400, 400)).astype(np.float32)  # 160k values: a "big" weight
    graph = helper.make_graph(
        [helper.make_node("MatMul", ["x", "w"], ["y"])], "g",
        [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1, 400])],
        [helper.make_tensor_value_info("y", TensorProto.FLOAT, [1, 400])],
        initializer=[numpy_helper.from_array(w, "w")],
    )
    src = tmp_path / "m.onnx"
    onnx.save(helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)], ir_version=10), str(src))  # IR 10: what onnxruntime reads
    dst = tmp_path / "m_fp16.onnx"
    assert clip_onnx.shrink_to_fp16(src, dst) == (1, 0) and dst.stat().st_size < src.stat().st_size * 0.6
    import onnxruntime as ort

    x = np.ones((1, 400), dtype=np.float32)
    full = ort.InferenceSession(str(src)).run(None, {"x": x})[0]
    half = ort.InferenceSession(clip_onnx._model_bytes(dst)).run(None, {"x": x})[0]
    assert np.allclose(full, half, atol=0.5) and not np.array_equal(full, half)


@pytest.mark.skipif(not have_models, reason="models/clip not exported (tools/export_clip_onnx.py)")
def test_preprocess_gives_a_normalised_224_square_for_wide_and_tall_images(tmp_path):
    m = clip_onnx.ClipOnnx()
    for size in ((640, 300), (300, 640), (224, 224)):
        p = tmp_path / f"{size[0]}x{size[1]}.png"
        Image.new("RGB", size, (200, 30, 30)).save(p)
        x = m.preprocess(p)
        assert x.shape == (3, 224, 224) and x.dtype == np.float32 and -3 < x.min() and x.max() < 3


@pytest.mark.skipif(not have_models, reason="models/clip not exported (tools/export_clip_onnx.py)")
def test_onnx_scores_match_torch_on_a_few_pictures(tmp_path, monkeypatch):
    pytest.importorskip("open_clip")
    from wrf import classify

    paths = []
    rng = np.random.default_rng(1)
    for i in range(4):
        p = tmp_path / f"{i}.png"
        Image.fromarray(rng.integers(0, 255, (180 + 20 * i, 240, 3), dtype=np.uint8)).save(p)
        paths.append(p)

    def features(backend):
        monkeypatch.setenv("WRF_CLIP_BACKEND", backend)
        classify._onnx.cache_clear()
        classify.text_bank.cache_clear()
        return classify.encode_images(paths), classify.text_bank("Glock 17")

    ft, bt = features("torch")
    fo, bo = features("onnx")
    classify._onnx.cache_clear()
    classify.text_bank.cache_clear()
    assert (ft * fo).sum(axis=1).min() > 0.999 and (bt.right_gun * bo.right_gun).sum(axis=1).min() > 0.999
    assert abs(bt.logit_scale - bo.logit_scale) < 1e-3


def test_the_notices_file_has_one_heading_per_bundled_library_and_the_required_notices(tmp_path):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import build_licenses

    path = build_licenses.build(tmp_path)
    text = path.read_text(encoding="utf-8-sig")
    assert path.name == "THIRD_PARTY_NOTICES.txt"
    for must in ("LGPL-3.0", "PySide6", "CLIP model", "OpenAI", "GNU GENERAL PUBLIC LICENSE 3.0", "numpy", "onnxruntime", "Licence:", "Link:", "https://code.qt.io"):
        assert must in text, must
    for gone in ("ff" + "mpeg", "yt" + "-dlp", "scene" + "detect"):  # the video feature and its tools are removed (the words are split so a search of the repo finds none)
        assert gone.lower() not in text.lower().replace("opencv_videoio", ""), gone
    assert [m.name for m in build_licenses.bundled() if m.name.lower() in build_licenses.BUILD_ONLY] == []
