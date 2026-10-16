from wrf import config, games
from wrf.models import ImageRecord, Scores


def rec(game):
    return ImageRecord(candidate=None, width=10, height=10, scores=Scores(game=game))


def test_split_games_by_threshold_keeps_order():
    a, b, c = rec(0.1), rec(config.GAME_MAX), rec(0.5)
    keep, dropped = games.split_games([a, b, c])
    assert keep == [a, c] and dropped == [b]
