from src.model.year_split_experiment import split_rows_by_year


def test_fixed_year_split_keeps_2024_2025_training_separate_from_later_holdout():
    rows = [
        {"date": "2024-01-01", "race_key": "a"},
        {"date": "2025-12-31", "race_key": "b"},
        {"date": "2026-01-01", "race_key": "c"},
        {"date": "2023-12-31", "race_key": "d"},
        {"date": "not-a-date", "race_key": "e"},
    ]
    train, evaluation, counts = split_rows_by_year(rows)
    assert {r["race_key"] for r in train} == {"a", "b"}
    assert {r["race_key"] for r in evaluation} == {"c"}
    assert not ({r["race_key"] for r in train} & {r["race_key"] for r in evaluation})
    assert counts["excluded_gap_rows"] == 1
    assert counts["excluded_undated_rows"] == 1


def test_fixed_year_split_does_not_train_on_2026_or_later():
    rows = [
        {"date": "2024-06-01", "race_key": "train-2024"},
        {"date": "2025-06-01", "race_key": "train-2025"},
        {"date": "2026-06-01", "race_key": "holdout-2026"},
        {"date": "2027-06-01", "race_key": "holdout-2027"},
    ]
    train, evaluation, _ = split_rows_by_year(rows)
    assert all(r["date"][:4] in {"2024", "2025"} for r in train)
    assert all(int(r["date"][:4]) > 2025 for r in evaluation)


def test_training_relative_features_are_scoped_to_each_race():
    import numpy as np
    from src.model.year_split_experiment import _race_relative_training_data

    race_a = [
        {"race_key": "race-a", "horse_name": "A", "history_starts": 10, "history_win_rate": 0.8, "history_top3_rate": 0.9, "history_top5_rate": 0.9, "history_recent_top3_rate": 0.8, "history_recent_top5_rate": 0.9, "history_recent_avg_finish": 2, "course_top3_rate": 0.8, "distance_top3_rate": 0.8, "distance": 2400, "runners_count": 2, "won": 1, "top3": 1},
        {"race_key": "race-a", "horse_name": "B", "history_starts": 2, "history_win_rate": 0.1, "history_top3_rate": 0.2, "history_top5_rate": 0.3, "history_recent_top3_rate": 0.2, "history_recent_top5_rate": 0.3, "history_recent_avg_finish": 8, "course_top3_rate": 0.2, "distance_top3_rate": 0.2, "distance": 2400, "runners_count": 2, "won": 0, "top3": 0},
    ]
    race_b = [
        {"race_key": "race-b", "horse_name": "C", "history_starts": 30, "history_win_rate": 0.5, "history_top3_rate": 0.5, "history_top5_rate": 0.7, "history_recent_top3_rate": 0.5, "history_recent_top5_rate": 0.7, "history_recent_avg_finish": 4, "course_top3_rate": 0.5, "distance_top3_rate": 0.5, "distance": 1800, "runners_count": 12, "won": 1, "top3": 1},
        {"race_key": "race-b", "horse_name": "D", "history_starts": 1, "history_win_rate": 0.0, "history_top3_rate": 0.0, "history_top5_rate": 0.0, "history_recent_top3_rate": 0.0, "history_recent_top5_rate": 0.0, "history_recent_avg_finish": 12, "course_top3_rate": 0.0, "distance_top3_rate": 0.0, "distance": 1800, "runners_count": 12, "won": 0, "top3": 0},
    ]
    x_alone, y_alone = _race_relative_training_data(race_a, "top3")
    x_together, y_together = _race_relative_training_data(race_a + race_b, "top3")
    assert np.allclose(x_alone, x_together[:2])
    assert y_alone.tolist() == y_together[:2].tolist()
