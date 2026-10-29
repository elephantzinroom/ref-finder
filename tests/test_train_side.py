"""R6 retraining tool (tools/train_side_model.py): where a label came from, the backup / rollback safety net, dropping labels, the thresholds."""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import train_side_model as t  # noqa: E402


def test_the_section_and_board_come_from_the_path():
    assert t.where(r"C:\Users\no\Documents\WeaponReferenceFinder\output\walther-p99\closeups\29_x.jpg") == ("closeups", "walther-p99")
    assert t.where("C:/o/ar-15/extra/angles/03_y.jpg") == ("angles", "ar-15") and t.where("x.jpg") == ("", "")


def point_at(tmp_path, monkeypatch):
    lab = tmp_path / "side_labels"
    lab.mkdir()
    monkeypatch.setattr(t, "LAB", lab)
    monkeypatch.setattr(t, "USER", lab / "user_labels.json")
    monkeypatch.setattr(t, "BACKUP", lab / "backup")
    monkeypatch.setattr(t, "OUT", tmp_path / "side_model.json")
    return lab


def test_a_backup_keeps_the_labels_and_the_model_and_rollback_puts_them_back(tmp_path, monkeypatch):
    point_at(tmp_path, monkeypatch)
    t.USER.write_text(json.dumps({"labels": {"a": {"v": "L", "name": "o/ar-15/closeups/1.jpg"}, "b": {"v": "R", "name": "o/glock/side/2.jpg"}}}))
    t.OUT.write_text('{"w": [1]}')
    folder = t.backup()
    n = t.drop({"closeups"}, set())
    t.OUT.write_text('{"w": [2]}')
    assert n == 1 and list(t.user_labels()) == ["b"]
    assert t.rollback() == 0
    assert set(t.user_labels()) == {"a", "b"} and json.loads(t.OUT.read_text()) == {"w": [1]} and folder.with_name(folder.name + "-used").exists()
    assert t.rollback() == 1  # nothing further back


def test_labels_can_be_dropped_by_board(tmp_path, monkeypatch):
    point_at(tmp_path, monkeypatch)
    t.USER.write_text(json.dumps({"labels": {"a": {"v": "L", "name": "o/ar-15/closeups/1.jpg"}, "b": {"v": "R", "name": "o/glock/side/2.jpg"}}}))
    assert t.drop(set(), {"glock"}) == 1 and list(t.user_labels()) == ["a"]


def test_the_threshold_is_the_smallest_that_reaches_the_target_and_closeups_may_need_more():
    rng = np.random.default_rng(1)
    y = np.array([1.0, -1.0] * 100)
    score = y * rng.uniform(0.05, 1.0, 200)
    wrong = rng.choice(np.where(np.abs(score) < 0.3)[0], 12, replace=False)
    score[wrong] *= -1  # the weak scores are the wrong ones
    low = t.threshold_for(score, y, 0.95)
    assert 0.1 <= low <= 0.45 and t.stats(score, y, low)["precision"] >= 0.95
    unclear = np.concatenate([y, np.zeros(60)])
    score2 = np.concatenate([score, rng.uniform(-0.6, 0.6, 60)])  # "no side" pictures get scores too
    assert t.threshold_for(score2, unclear, 0.95, 0.10) > t.threshold_for(score2, unclear, 0.95)
