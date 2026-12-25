#!/usr/bin/env python3
"""Build private, local Harness Racing API trot form features from archive exports.

This offline importer makes no provider requests and never writes vendor data
into tracked repository paths. Inputs should be legally obtained archive
NDJSON/JSON exports. Outputs are restricted to data/private_vendor/harness_trot,
which is git-ignored.
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterable, Iterator

BASE_DIR = Path(__file__).resolve().parents[1]
DATASET_FILE = BASE_DIR / "data" / "dataset" / "training_dataset_clean.json"
PRIVATE_OUTPUT_DIR = BASE_DIR / "data" / "private_vendor" / "harness_trot"

sys.path.insert(0, str(BASE_DIR))
from src.model.harness_trot_performance import (  # noqa: E402
    build_prior_km_time_features,
    join_harness_races,
)


def _records_from_payload(payload: Any, source_name: str) -> Iterator[dict[str, Any]]:
    if isinstance(payload, dict) and isinstance(payload.get("data"), list):
        records = payload["data"]
    elif isinstance(payload, list):
        records = payload
    else:
        records = [payload]
    for record in records:
        if not isinstance(record, dict):
            raise ValueError(f"Non-object race record in {source_name}")
        yield record


def iter_archive_records(paths: Iterable[str | Path]) -> Iterator[dict[str, Any]]:
    """Read yearly NDJSON.GZ exports or regular JSON exports without copying them."""
    for source in paths:
        path = Path(source)
        opener = gzip.open if path.name.lower().endswith(".gz") else open
        is_ndjson = ".ndjson" in path.name.lower() or path.name.lower().endswith(".jsonl")
        with opener(path, "rt", encoding="utf-8") as handle:
            if not is_ndjson:
                try:
                    payload = json.load(handle)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSON document in {path.name}") from exc
                yield from _records_from_payload(payload, path.name)
                continue

            for line_number, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                try:
                    payload = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        f"Invalid NDJSON in {path.name} at line {line_number}"
                    ) from exc
                yield from _records_from_payload(payload, f"{path.name}:{line_number}")


def _unique_provider_races(races: Iterable[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    unique: list[dict[str, Any]] = []
    seen: set[str] = set()
    duplicate_count = 0
    for race in races:
        race_id = race.get("id")
        if not isinstance(race_id, str) or not race_id.strip():
            duplicate_count += 1
            continue
        if race_id in seen:
            duplicate_count += 1
            continue
        seen.add(race_id)
        unique.append(race)
    return unique, duplicate_count


def _write_jsonl_gz(path: Path, rows: Iterable[dict[str, Any]]) -> int:
    count = 0
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
            handle.write("\n")
            count += 1
    return count


def build_private_features(
    archive_files: list[str],
    *,
    historical_dataset: Path = DATASET_FILE,
    output_dir: Path = PRIVATE_OUTPUT_DIR,
) -> dict[str, Any]:
    """Join local archive exports and write derived research tables privately."""
    private_root = PRIVATE_OUTPUT_DIR.resolve()
    resolved_output = output_dir.resolve()
    if resolved_output != private_root:
        raise ValueError(
            "Output is fixed to the git-ignored data/private_vendor/harness_trot directory."
        )
    if not historical_dataset.is_file():
        raise FileNotFoundError(f"Historical dataset not found: {historical_dataset}")

    archive_races, duplicate_count = _unique_provider_races(iter_archive_records(archive_files))
    if duplicate_count:
        raise ValueError(
            f"Archive exports contained {duplicate_count} missing or duplicate race IDs; "
            "use non-overlapping, complete-year files and retry."
        )

    with historical_dataset.open("r", encoding="utf-8") as handle:
        historical_rows = json.load(handle)
    if not isinstance(historical_rows, list):
        raise ValueError("Historical training dataset must be a JSON list.")

    joined, join_report = join_harness_races(archive_races, historical_rows)
    if not joined:
        report = {
            "status": "blocked_no_unambiguous_joins",
            "archive_races_loaded": len(archive_races),
            "historical_rows": len(historical_rows),
            "join": join_report,
            "raw_provider_data_written": False,
        }
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "join_report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return report

    prior_features = build_prior_km_time_features(joined)
    output_dir.mkdir(parents=True, exist_ok=True)
    joined_count = _write_jsonl_gz(output_dir / "joined_runner_history.jsonl.gz", joined)
    feature_count = _write_jsonl_gz(output_dir / "prior_km_time_features.jsonl.gz", prior_features)

    dated = [str(race.get("date"))[:10] for race in archive_races if race.get("date")]
    gaits = Counter(str(race.get("gait") or "unknown") for race in archive_races)
    joined_timed = sum(
        row.get("provider_km_time_seconds_per_km") is not None for row in joined
    )
    joined_priced = sum(
        row.get("provider_final_win_odds_decimal") is not None for row in joined
    )
    report = {
        "status": "local_research_tables_built",
        "archive_races_loaded": len(archive_races),
        "archive_first_date": min(dated) if dated else None,
        "archive_last_date": max(dated) if dated else None,
        "archive_race_gaits": dict(sorted(gaits.items())),
        "historical_rows": len(historical_rows),
        "join": join_report,
        "joined_runner_rows": joined_count,
        "joined_runner_rows_with_km_time": joined_timed,
        "joined_runner_rows_with_final_odds": joined_priced,
        "joined_runner_km_time_coverage_pct": round(100 * joined_timed / joined_count, 1) if joined_count else None,
        "joined_runner_final_odds_coverage_pct": round(100 * joined_priced / joined_count, 1) if joined_count else None,
        "prior_feature_rows": feature_count,
        "output_directory": "data/private_vendor/harness_trot",
        "raw_provider_archive_copied": False,
        "training_or_promotion_performed": False,
        "note": (
            "Local derived research tables only. Validate joined race and runner coverage "
            "by season, track and gait before any challenger training. Same-day data is "
            "excluded from prior-time features."
        ),
    }
    (output_dir / "join_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build private local French trot performance tables from lawful archive exports."
    )
    parser.add_argument(
        "--archive-files",
        nargs="+",
        required=True,
        help="Non-overlapping Harness Racing API .ndjson.gz or .json archive export files.",
    )
    parser.add_argument(
        "--historical-dataset",
        type=Path,
        default=DATASET_FILE,
        help="Existing historical program/result dataset JSON path.",
    )
    args = parser.parse_args()
    try:
        report = build_private_features(
            args.archive_files,
            historical_dataset=args.historical_dataset,
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"Private Harness archive import failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report.get("status") == "local_research_tables_built" else 2


if __name__ == "__main__":
    raise SystemExit(main())
