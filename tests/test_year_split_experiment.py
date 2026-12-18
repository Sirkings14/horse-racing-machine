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
