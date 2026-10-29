"""R6 labelling tool (tools/label_sides.py): which pictures it offers, how labels are kept, undo."""

import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import label_sides  # noqa: E402


def make(folder, name, colour=(10, 10, 10)):
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / name
    Image.new("RGB", (900, 400), colour).save(f)
    return f


def test_only_board_pictures_are_offered_and_the_order_is_fixed(tmp_path):
    a, b = make(tmp_path / "ar-15" / "side", "1.jpg", (1, 1, 1)), make(tmp_path / "ar-15" / "angles", "2.png", (2, 2, 2))
    make(tmp_path / "ar-15" / "diagrams", "3.jpg")
    make(tmp_path / "ar-15" / "patents", "4.jpg")
    got = label_sides.collect([tmp_path])
    assert set(got) == {a, b} and label_sides.collect([tmp_path]) == got


def test_a_picture_is_known_by_its_content_not_its_name(tmp_path):
    a = make(tmp_path, "a.jpg", (5, 5, 5))
    b = tmp_path / "renamed.jpg"
    b.write_bytes(a.read_bytes())
    assert label_sides.file_key(a) == label_sides.file_key(b) != label_sides.file_key(make(tmp_path, "c.jpg", (6, 6, 6)))


def test_labels_are_saved_at_once_skipped_next_time_and_can_be_undone(tmp_path):
    f = tmp_path / "labels.json"
    s = label_sides.Store(f)
    s.add("k1", "L", "x")
    s.add("k2", "R")
    s.add("k3", "N")
    again = label_sides.Store(f)
    assert again.has("k1") and again.counts() == {"L": 1, "R": 1, "N": 1}
    assert again.undo() == "k3" and not label_sides.Store(f).has("k3") and label_sides.Store(f).counts()["N"] == 0
    assert label_sides.Store(tmp_path / "none.json").undo() is None


def test_a_small_copy_is_kept_for_training(tmp_path):
    src = make(tmp_path, "big.jpg")
    label_sides.keep_copy(src, "abc", tmp_path / "copies")
    with Image.open(tmp_path / "copies" / "abc.jpg") as im:
        assert max(im.size) == 800
