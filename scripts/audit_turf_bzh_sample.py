#!/usr/bin/env python3
"""Aggregate-only audit of the public seven-day turf.bzh sample ZIP.

The ZIP is downloaded manually from turf.bzh and stays on the user's machine.
This script does not call turf.bzh, extract files to disk, persist race/runner
rows, or print horse/driver names. It writes only aggregate metrics to the
git-ignored data/private_vendor/turf_bzh directory.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
import statistics
import unicodedata
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Any, Iterable

BASE_DIR = Path(__file__).resolve().parents[1]
PRIVATE_OUTPUT_DIR = BASE_DIR / "data" / "private_vendor" / "turf_bzh"
EXPECTED_SHA256 = "feabff065c764d4cda18845ee2f3877c94076c1f8fae13b0308de689268d131a"
EXPECTED_SAMPLE_DATES = ("2026-11-30", "2026-12-06")

ALIASES = {
    "date": ("date", "jour", "journee"),
    "course": ("code_course", "course", "codecourse", "course_code"),
    "track": ("hippodrome", "track", "racecourse", "venue"),
    "runner": ("numero", "num_partant", "numero_partant", "n_partant", "num", "n", "no"),
    "timestamp": ("horodatage", "timestamp", "date_heure", "datetime", "heure", "heure_releve", "heure_lecture", "heure_cote"),
    "odds": ("cote", "odds", "cote_sg", "cote_simple_gagnant"),
    "operator": ("operateur", "operator", "source_cote"),
    "mass": ("masse", "pool", "origine_masse"),
    "final": ("finale", "is_final", "cote_finale"),
    "off_time": ("heure_depart", "depart", "heure_off", "off_time", "horaire_depart", "heure"),
    "discipline": ("discipline", "gait", "specialite"),
    "reduction": ("reduction_s", "reduction", "km_time_seconds"),
    "total_time": ("temps_s", "temps", "finish_time_s"),
    "incident": ("incident", "statut_incident"),
}


def _norm_header(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or "").strip().casefold())
    text = text.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]", "", text)


def _resolve_columns(headers: Iterable[str]) -> dict[str, str | None]:
    normalized = {_norm_header(header): header for header in headers}
    result: dict[str, str | None] = {}
    for field, candidates in ALIASES.items():
        result[field] = next(
            (normalized[_norm_header(candidate)] for candidate in candidates
             if _norm_header(candidate) in normalized),
            None,
        )
    return result


def _read_csv_member(zf: zipfile.ZipFile, member: str) -> tuple[list[dict[str, str]], list[str]]:
    raw = zf.read(member)
    text = raw.decode("utf-8-sig")
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        delimiter = ";" if sample.count(";") > sample.count(",") else ","
        reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    else:
        reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    headers = list(reader.fieldnames or [])
    rows = [dict(row) for row in reader]
    return rows, headers


def _parse_number(value: Any) -> float | None:
    if value is None:
        return None
    raw = str(value).strip().replace("\u00a0", "").replace(" ", "").replace(",", ".")
    if not raw:
        return None
    try:
        number = float(raw)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _parse_bool(value: Any) -> bool | None:
    if value is None or str(value).strip() == "":
        return None
    token = str(value).strip().casefold()
    if token in {"1", "true", "yes", "oui", "vrai"}:
        return True
    if token in {"0", "false", "no", "non", "faux"}:
        return False
    return None


def _row_value(row: dict[str, str], columns: dict[str, str | None], field: str) -> str:
    column = columns.get(field)
    return str(row.get(column, "") if column else "").strip()


def _race_date(row: dict[str, str], columns: dict[str, str | None], member: str) -> str:
    value = _row_value(row, columns, "date")
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y%m%d"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue
    match = re.search(r"(\d{4}-\d{2}-\d{2})/", member)
    return match.group(1) if match else ""


def _parse_local_datetime(value: str, race_date: str) -> datetime | None:
    raw = value.strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            return parsed.astimezone(ZoneInfo("Europe/Paris")).replace(tzinfo=None)
        return parsed
    except ValueError:
        pass
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            parsed_time = datetime.strptime(raw, fmt).time()
            day = date.fromisoformat(race_date)
            return datetime.combine(day, parsed_time)
        except ValueError:
            continue
    return None


def _unique_day_members(names: list[str]) -> list[str]:
    days = set()
    for name in names:
        match = re.match(r"(\d{4}-\d{2}-\d{2})/", name)
        if match:
            days.add(match.group(1))
    return sorted(days)


def _select_csv_member(names: list[str], filename: str) -> str | None:
    preferred = filename.casefold()
    root = next(
        (name for name in names if name.casefold() == preferred),
        None,
    )
    return root


def _write_private_report(report: dict[str, Any], output_dir: Path) -> None:
    private_root = PRIVATE_OUTPUT_DIR.resolve()
    if output_dir.resolve() != private_root:
        raise ValueError(
            "Report output is fixed to data/private_vendor/turf_bzh (git-ignored)."
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / "sample_audit_report.json"
    target.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def audit_sample_zip(
    sample_zip: str | Path,
    *,
    output_dir: Path = PRIVATE_OUTPUT_DIR,
    verify_sha256: bool = True,
) -> dict[str, Any]:
    path = Path(sample_zip)
    if not path.is_file():
        raise FileNotFoundError(f"Sample ZIP not found: {path}")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    checksum_matches = digest == EXPECTED_SHA256
    if verify_sha256 and not checksum_matches:
        raise ValueError(
            "Sample SHA-256 does not match the published turf.bzh sample checksum. "
            "Check that you downloaded the official seven-day sample ZIP."
        )

    with zipfile.ZipFile(path) as zf:
        bad_member = zf.testzip()
        if bad_member:
            raise ValueError(f"ZIP integrity check failed at member: {Path(bad_member).name}")
        names = [name for name in zf.namelist() if not name.endswith("/")]
        days = _unique_day_members(names)
        start_day = date.fromisoformat(EXPECTED_SAMPLE_DATES[0])
        expected_days = [
            (start_day + timedelta(days=offset)).isoformat()
            for offset in range(7)
        ]

        partants_member = _select_csv_member(names, "partants.csv")
        chronos_member = _select_csv_member(names, "chronos.csv")
        odds_member = _select_csv_member(names, "cotes_historique.csv")

        if partants_member is None or chronos_member is None or odds_member is None:
            missing = [
                name for name, member in (
                    ("partants.csv", partants_member),
                    ("chronos.csv", chronos_member),
                    ("cotes_historique.csv", odds_member),
                ) if member is None
            ]
            raise ValueError("Sample ZIP is missing required CSV files: " + ", ".join(missing))

        partants, partants_headers = _read_csv_member(zf, partants_member)
        chronos, chronos_headers = _read_csv_member(zf, chronos_member)
        odds_rows, odds_headers = _read_csv_member(zf, odds_member)

    pcols = _resolve_columns(partants_headers)
    ccols = _resolve_columns(chronos_headers)
    ocols = _resolve_columns(odds_headers)

    partant_fields_ok = all(pcols.get(key) for key in ("date", "course", "track", "runner"))
    chrono_fields_ok = all(ccols.get(key) for key in ("date", "course", "track", "runner", "discipline"))
    odds_core_fields_ok = all(ocols.get(key) for key in ("date", "course", "runner", "timestamp", "odds"))
    odds_track_column_present = bool(ocols.get("track"))

    declared_fields: dict[tuple[str, str, str], set[str]] = defaultdict(set)
    scheduled_off: dict[tuple[str, str, str], datetime] = {}
    partant_races: set[tuple[str, str, str]] = set()
    for row in partants:
        race_date = _race_date(row, pcols, partants_member)
        course = _row_value(row, pcols, "course").upper()
        track = _row_value(row, pcols, "track").upper()
        runner = _row_value(row, pcols, "runner")
        if race_date and course and track and runner:
            race_key = (race_date, course, track)
            declared_fields[race_key].add(runner)
            partant_races.add(race_key)
            off_time = _parse_local_datetime(_row_value(row, pcols, "off_time"), race_date)
            if off_time is not None:
                scheduled_off[race_key] = off_time

    tracks_by_day_course: dict[tuple[str, str], set[str]] = defaultdict(set)
    for race_date, course, track in partant_races:
        tracks_by_day_course[(race_date, course)].add(track)
    ambiguous_odds_race_keys = {
        key for key, tracks in tracks_by_day_course.items() if len(tracks) != 1
    }
    odds_fields_ok = odds_core_fields_ok and (
        odds_track_column_present or bool(tracks_by_day_course)
    )
    odds_track_resolved_rows = 0
    odds_track_unresolved_rows = 0

    chrono_gaits: Counter[str] = Counter()
    chrono_incidents: Counter[str] = Counter()
    chrono_rows_valid = 0
    chrono_reductions = 0
    chrono_times = 0
    chrono_join_keys: set[tuple[str, str, str, str]] = set()
    chrono_malformed = 0
    chrono_track_resolved_rows = 0
    chrono_track_unresolved_rows = 0
    if chrono_fields_ok:
        for row in chronos:
            race_date = _race_date(row, ccols, chronos_member)
            course = _row_value(row, ccols, "course").upper()
            raw_track = _row_value(row, ccols, "track").upper()
            candidate_tracks = tracks_by_day_course.get((race_date, course), set())
            if raw_track in candidate_tracks:
                track = raw_track
                chrono_track_resolved_rows += 1
            elif len(candidate_tracks) == 1:
                track = next(iter(candidate_tracks))
                chrono_track_resolved_rows += 1
            else:
                track = ""
                chrono_track_unresolved_rows += 1
            runner = _row_value(row, ccols, "runner")
            discipline = _row_value(row, ccols, "discipline").casefold()
            if race_date and course and track and runner:
                chrono_rows_valid += 1
                chrono_join_keys.add((race_date, course, track, runner))
            if discipline:
                chrono_gaits[discipline] += 1
            reduction = _parse_number(_row_value(row, ccols, "reduction"))
            total_time = _parse_number(_row_value(row, ccols, "total_time"))
            incident = _row_value(row, ccols, "incident")
            if reduction is not None and reduction > 0:
                chrono_reductions += 1
            elif _row_value(row, ccols, "reduction"):
                chrono_malformed += 1
            if total_time is not None and total_time > 0:
                chrono_times += 1
            if incident:
                chrono_incidents[incident] += 1

    odds_snapshot_runners: dict[tuple[str, str, str, str, str, str], set[str]] = defaultdict(set)
    odds_snapshot_rows: Counter[tuple[str, str, str, str, str, str]] = Counter()
    odds_snapshot_pre_off: dict[tuple[str, str, str, str, str, str], bool | None] = {}
    odds_ops: Counter[str] = Counter()
    odds_masses: Counter[str] = Counter()
    odds_valid = 0
    odds_timestamp_valid = 0
    odds_bad_timestamp = 0
    odds_final_true = 0
    odds_final_false = 0
    odds_join_keys: set[tuple[str, str, str, str]] = set()
    odds_intervals_minutes: list[float] = []
    per_runner_times: dict[tuple[str, str, str, str, str, str], list[datetime]] = defaultdict(list)

    if odds_fields_ok:
        for row in odds_rows:
            race_date = _race_date(row, ocols, odds_member)
            course = _row_value(row, ocols, "course").upper()
            track = _row_value(row, ocols, "track").upper()
            if not track and race_date and course:
                candidate_tracks = tracks_by_day_course.get((race_date, course), set())
                if len(candidate_tracks) == 1:
                    track = next(iter(candidate_tracks))
                    odds_track_resolved_rows += 1
                else:
                    odds_track_unresolved_rows += 1
            elif track:
                odds_track_resolved_rows += 1
            runner = _row_value(row, ocols, "runner")
            raw_time = _row_value(row, ocols, "timestamp")
            timestamp = _parse_local_datetime(raw_time, race_date)
            odds = _parse_number(_row_value(row, ocols, "odds"))
            operator = _row_value(row, ocols, "operator") or "unknown"
            mass = _row_value(row, ocols, "mass") or "unknown"
            final_flag = _parse_bool(_row_value(row, ocols, "final"))
            if final_flag is True:
                odds_final_true += 1
            elif final_flag is False:
                odds_final_false += 1
            if operator:
                odds_ops[operator] += 1
            if mass:
                odds_masses[mass] += 1
            if race_date and course and track and runner:
                odds_join_keys.add((race_date, course, track, runner))
            if not (race_date and course and track and runner and timestamp is not None):
                if raw_time:
                    odds_bad_timestamp += 1
                continue
            odds_timestamp_valid += 1
            if odds is None or odds <= 0:
                continue
            odds_valid += 1
            race_key = (race_date, course, track)
            snapshot_key = (race_date, course, track, operator, mass, timestamp.isoformat(timespec="seconds"))
            odds_snapshot_runners[snapshot_key].add(runner)
            odds_snapshot_rows[snapshot_key] += 1
            if race_key in scheduled_off:
                odds_snapshot_pre_off[snapshot_key] = timestamp < scheduled_off[race_key]
            else:
                odds_snapshot_pre_off[snapshot_key] = None
            per_runner_key = (race_date, course, track, runner, operator, mass)
            per_runner_times[per_runner_key].append(timestamp)

    full_field_snapshots = 0
    pre_off_snapshots = 0
    post_off_snapshots = 0
    off_time_unknown_snapshots = 0
    snapshot_sizes: list[int] = []
    for key, runners in odds_snapshot_runners.items():
        snapshot_sizes.append(len(runners))
        race_key = (key[0], key[1], key[2])
        expected_runners = declared_fields.get(race_key, set())
        # A count match is not enough: one missing runner plus one unrelated
        # number must never be labelled a complete declared-field snapshot.
        if expected_runners and runners == expected_runners:
            full_field_snapshots += 1
        state = odds_snapshot_pre_off.get(key)
        if state is True:
            pre_off_snapshots += 1
        elif state is False:
            post_off_snapshots += 1
        else:
            off_time_unknown_snapshots += 1

    for timestamps in per_runner_times.values():
        ordered = sorted(set(timestamps))
        for before, after in zip(ordered, ordered[1:]):
            gap = (after - before).total_seconds() / 60.0
            if gap >= 0:
                odds_intervals_minutes.append(gap)

    odds_runner_match_rate = None
    if odds_join_keys:
        odds_runner_match_rate = round(
            100.0 * len(odds_join_keys.intersection({
                key for race_key, runners in declared_fields.items()
                for key in ((race_key[0], race_key[1], race_key[2], runner) for runner in runners)
            })) / len(odds_join_keys),
            1,
        )

    chrono_runner_match_rate = None
    if chrono_join_keys:
        chrono_runner_match_rate = round(
            100.0 * len(chrono_join_keys.intersection({
                key for race_key, runners in declared_fields.items()
                for key in ((race_key[0], race_key[1], race_key[2], runner) for runner in runners)
            })) / len(chrono_join_keys),
            1,
        )

    report = {
        "source": "turf.bzh public seven-day sample",
        "sample_sha256": digest,
        "published_sha256_match": checksum_matches,
        "zip_integrity": "passed",
        "sample_days": days,
        "day_count": len(days),
        "published_sample_window_matches": days == expected_days,
        "expected_sample_days": expected_days,
        "files": {
            "partants_csv": partants_member,
            "chronos_csv": chronos_member,
            "cotes_historique_csv": odds_member,
            "sample_has_schema_json": any(Path(name).name.casefold() == "schema.json" for name in names),
            "sample_has_manifest_json": any(Path(name).name.casefold() == "manifest.json" for name in names),
        },
        "schema_check": {
            "partants_identity_fields_present": partant_fields_ok,
            "chronos_identity_fields_present": chrono_fields_ok,
            "odds_identity_time_price_fields_present": odds_fields_ok,
            "partants_headers": partants_headers,
            "chronos_headers": chronos_headers,
            "odds_headers": odds_headers,
        },
        "partants": {
            "rows": len(partants),
            "unique_races": len(partant_races),
            "unique_runners": sum(len(runners) for runners in declared_fields.values()),
        },
        "trot_chronos_track_resolution": {
            "rows_with_resolved_track": chrono_track_resolved_rows,
            "rows_with_unresolved_track": chrono_track_unresolved_rows,
            "resolution_rule": "Use exact declared venue when it matches; otherwise use the sole declared venue for the same date and course code. Leave ambiguous keys unresolved.",
        },
        "trot_chronos": {
            "rows": len(chronos),
            "valid_join_key_rows": chrono_rows_valid,
            "gait_rows": dict(sorted(chrono_gaits.items())),
            "km_reduction_present_rows": chrono_reductions,
            "total_time_present_rows": chrono_times,
            "incident_counts": dict(sorted(chrono_incidents.items())),
            "malformed_reduction_rows": chrono_malformed,
            "runner_key_match_to_partants_pct": chrono_runner_match_rate,
        },
        "odds_track_resolution": {
            "track_column_present_in_combined_odds_csv": odds_track_column_present,
            "rows_with_resolved_track": odds_track_resolved_rows,
            "rows_with_unresolved_track": odds_track_unresolved_rows,
            "ambiguous_date_course_keys": len(ambiguous_odds_race_keys),
            "resolution_rule": "Use the unique declared partants hippodrome for the same date and course code; leave ambiguous keys unresolved.",
        },
        "timestamped_odds": {
            "rows": len(odds_rows),
            "valid_race_runner_timestamp_rows": odds_timestamp_valid,
            "valid_positive_decimal_odds_rows": odds_valid,
            "invalid_timestamp_rows": odds_bad_timestamp,
            "final_flag_true_rows": odds_final_true,
            "final_flag_false_rows": odds_final_false,
            "unique_race_runner_keys": len(odds_join_keys),
            "runner_key_match_to_partants_pct": odds_runner_match_rate,
            "unique_snapshots": len(odds_snapshot_runners),
            "complete_declared_field_snapshots": full_field_snapshots,
            "pre_off_snapshots_when_off_time_available": pre_off_snapshots,
            "post_off_snapshots_when_off_time_available": post_off_snapshots,
            "snapshots_without_resolved_off_time": off_time_unknown_snapshots,
            "operator_rows": dict(sorted(odds_ops.items())),
            "mass_rows": dict(sorted(odds_masses.items())),
            "median_minutes_between_reads_per_runner": (
                round(statistics.median(odds_intervals_minutes), 2)
                if odds_intervals_minutes else None
            ),
        },
        "output_policy": {
            "raw_sample_extracted": False,
            "raw_rows_persisted": False,
            "horse_names_or_ids_emitted": False,
            "report_path": "data/private_vendor/turf_bzh/sample_audit_report.json",
        },
        "limitations": [
            "The sample spans seven days and is not a multi-year backtest.",
            "The chronos are post-race trot results, not intermediate sectional splits or in-running positions.",
            "The documented sample is for personal evaluation only; commercial use and redistribution are prohibited.",
            "The combined cotes_historique.csv may omit hippodrome; track is resolved only when date plus course code maps to exactly one declared partants venue. Ambiguous keys are excluded from joins.",
            "Odds observations have variable collection intervals; use their timestamps rather than assuming a fixed five-minute cadence.",
            "The sample's final-price flags and scheduled off times must be validated before labeling any quote pre-off or final.",
        ],
    }

    _write_private_report(report, output_dir)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Aggregate-only audit of the public turf.bzh seven-day sample ZIP."
    )
    parser.add_argument("--sample-zip", required=True, help="Path to the downloaded official ZIP.")
    parser.add_argument(
        "--allow-sha-mismatch",
        action="store_true",
        help="Inspect a newer official sample if turf.bzh has changed the published ZIP.",
    )
    args = parser.parse_args()
    try:
        report = audit_sample_zip(
            args.sample_zip,
            verify_sha256=not args.allow_sha_mismatch,
        )
    except (OSError, ValueError, zipfile.BadZipFile, UnicodeDecodeError) as exc:
        print(f"turf.bzh sample audit failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if not all(report["schema_check"].values()):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
