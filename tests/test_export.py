import csv
from pathlib import Path

from wrf import export
from wrf.models import Candidate, ImageRecord, Placement


def make(tmp_path: Path, name: str, section: str, rank: int, domain="a.example", page="http://a/p"):
    src = tmp_path / "cache" / name
    src.parent.mkdir(exist_ok=True)
    src.write_bytes(name.encode())
    cand = Candidate(f"http://a/{name}", page, domain, None, None, "t")
    rec = ImageRecord(candidate=cand, path=src)
    rec.placement = Placement(section, rank, 0.5 + rank / 100)
    return rec


def test_slugify():
    assert export.slugify("Glock 17 Gen 4") == "glock-17-gen-4"
    assert export.slugify("  AK-74M!! ") == "ak-74m"
    assert export.slugify("???") == "gun"


def test_file_name_pads_rank_and_sanitises_domain():
    assert export.file_name(3, "forum.example", Path("x.JPG")) == "03_forum.example.jpg"
    assert export.file_name(12, "we ird/dom:ain", Path("x")) == "12_we_ird_dom_ain.jpg"
    assert export.file_name(1, "", Path("x.png")) == "01_unknown.png"


def test_export_writes_folders_and_csv(tmp_path):
    a = make(tmp_path, "a.jpg", "side", 1)
    b = make(tmp_path, "b.png", "side", 2, domain="b.example", page=None)
    c = make(tmp_path, "c.jpg", "wear", 1)
    board = {"side": [a, b], "orthos": [], "angles": [], "closeups": [], "wear": [c]}
    out = tmp_path / "output" / "gun"
    rows = export.export_all(board, out)
    assert (out / "side" / "01_a.example.jpg").read_bytes() == b"a.jpg"
    assert (out / "side" / "02_b.example.png").is_file()
    assert (out / "wear" / "01_a.example.jpg").is_file()
    assert not (out / "orthos").exists()  # empty sections get no folder
    with open(out / "sources.csv", newline="", encoding="utf-8") as fh:
        read = list(csv.DictReader(fh))
    assert list(read[0]) == export.CSV_COLUMNS
    assert [r["file"] for r in read] == ["side/01_a.example.jpg", "side/02_b.example.png", "wear/01_a.example.jpg"]
    assert read[1]["page_url"] == "" and read[0]["image_url"] == "http://a/a.jpg"
    assert rows[0]["rank"] == 1


def test_rerun_clears_stale_images_but_not_foreign_files(tmp_path):
    out = tmp_path / "out"
    first = {"side": [make(tmp_path, "a.jpg", "side", 1)], "wear": [make(tmp_path, "w.jpg", "wear", 1)]}
    export.export_all(first, out)
    (out / "notes.txt").write_text("keep me")
    export.export_all({"side": [make(tmp_path, "b.jpg", "side", 1, domain="b.example")]}, out)
    assert not (out / "wear").exists()
    assert not (out / "side" / "01_a.example.jpg").exists()
    assert (out / "side" / "01_b.example.jpg").is_file()
    assert (out / "notes.txt").read_text() == "keep me"


def test_empty_board_still_writes_header(tmp_path):
    export.export_all({}, tmp_path / "o")
    text = (tmp_path / "o" / "sources.csv").read_text(encoding="utf-8")
    assert text.strip() == ",".join(export.CSV_COLUMNS)


def test_extras_go_to_their_own_folder_and_csv_rows(tmp_path):
    a = make(tmp_path, "a.jpg", "side", 1)
    b = make(tmp_path, "b.jpg", "side", 1, domain="b.example")  # an extra: ranked 1st among extras
    c = make(tmp_path, "c.jpg", "wear", 1, domain="c.example")
    out = tmp_path / "out"
    rows = export.export_all({"side": [a]}, out, {"side": [b], "wear": [c]})
    assert (out / "side" / "01_a.example.jpg").is_file()
    assert (out / "extra" / "side" / "01_b.example.jpg").is_file()
    assert (out / "extra" / "wear" / "01_c.example.jpg").is_file()
    assert [r["section"] for r in rows] == ["side", "extra:side", "extra:wear"]
    assert "extra:side" in (out / "sources.csv").read_text(encoding="utf-8")


def test_rerun_clears_old_extras_too(tmp_path):
    out = tmp_path / "out"
    export.export_all({"side": [make(tmp_path, "a.jpg", "side", 1)]}, out,
                      {"side": [make(tmp_path, "b.jpg", "side", 1, domain="b.example")]})
    assert (out / "extra" / "side" / "01_b.example.jpg").is_file()
    export.export_all({"side": [make(tmp_path, "a2.jpg", "side", 1)]}, out)
    assert not (out / "extra").exists()


def test_write_summary(tmp_path):
    path = export.write_summary(["one", "two"], tmp_path)
    assert path.name == "run_summary.txt" and path.read_text(encoding="utf-8") == "one\ntwo\n"
