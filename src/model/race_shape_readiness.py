from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

BASE_DIR = Path(__file__).resolve().parents[2]
DATASET_FILE = BASE_DIR / "data" / "dataset" / "training_dataset_clean.json"
PROGRAMS_DIR = BASE_DIR / "data" / "structured" / "programs"
OUTPUT_FILE = BASE_DIR / "data" / "evaluation" / "race_shape_readiness_report.json"

FIELD_ALIASES = {
    "running_style": {"running_style", "runningstyle", "style_of_running", "style_de_course", "profil_de_course"},
    "early_speed": {"early_speed", "early_pace", "early_speed_rating", "pace_early", "vitesse_initiale", "vitesse_de_depart", "allure_initiale"},
    "sectional_times": {"sectional_times", "sectionals", "split_times", "intermediate_times", "temps_intermediaires", "chronos_intermediaires"},
    "in_running_positions": {"in_running_positions", "running_positions", "positions_in_running", "intermediate_positions", "positions_intermediaires", "position_at_1000m", "position_at_600m"},
    "speed_figures": {"speed_figure", "speed_rating", "rating_vitesse", "figure_vitesse"},
}
REQUIRED_GROUPS = ("sectional_times", "in_running_positions")
MIN_REQUIRED_RECORDS = 100
MIN_REQUIRED_COVERAGE = 0.10


def _key(value: Any) -> str:
    return str(value or "").strip().lower().replace("-", "_").replace(" ", "_")


def _present(value: Any) -> bool:
    return value is not None and value != "" and value != [] and value != {}


def _horse_records(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for field in ("horses", "rows"):
            rows = payload.get(field)
            if isinstance(rows, list):
                return [row for row in rows if isinstance(row, dict)]
    return []


def _has_nonempty_alias(value: Any, aliases: set[str]) -> bool:
    if isinstance(value, dict):
        for key, child in value.items():
            if _key(key) in aliases and _present(child):
                return True
            if _has_nonempty_alias(child, aliases):
                return True
    elif isinstance(value, list):
        return any(_has_nonempty_alias(child, aliases) for child in value)
    return False


def audit_records(records: Iterable[dict[str, Any]], source: str) -> dict[str, Any]:
    rows = list(records)
    groups = {}
    for group, aliases in FIELD_ALIASES.items():
        count = sum(_has_nonempty_alias(row, aliases) for row in rows)
        groups[group] = {"records_with_evidence": count, "coverage": round(count / len(rows), 6) if rows else 0.0}
    return {"source": source, "horse_records": len(rows), "groups": groups}


def build_report(dataset_rows: list[dict[str, Any]], program_rows: list[dict[str, Any]]) -> dict[str, Any]:
    sources = [audit_records(dataset_rows, "training_dataset"), audit_records(program_rows, "structured_programs")]
    total = sum(source["horse_records"] for source in sources)
    combined = []
    for group in FIELD_ALIASES:
        count = sum(source["groups"][group]["records_with_evidence"] for source in sources)
        combined.append({"group": group, "records_with_evidence": count, "coverage": round(count / total, 6) if total else 0.0})
    by_group = {item["group"]: item for item in combined}
    ready = all(by_group[group]["records_with_evidence"] >= MIN_REQUIRED_RECORDS and by_group[group]["coverage"] >= MIN_REQUIRED_COVERAGE for group in REQUIRED_GROUPS)
    status = "ready_for_research" if ready else ("partial_direct_pace_evidence" if any(item["records_with_evidence"] for item in combined) else "blocked_no_direct_pace_evidence")
    return {
        "method": "explicit_field_coverage_audit",
        "status": status,
        "race_shape_evidence_ready": ready,
        "minimum_required_records_per_group": MIN_REQUIRED_RECORDS,
        "minimum_required_coverage": MIN_REQUIRED_COVERAGE,
        "required_groups": list(REQUIRED_GROUPS),
        "sources": sources,
        "combined": combined,
        "policy": {"narrative_descriptions_are_not_pace_measurements": True, "finishing_positions_are_not_in_running_positions": True, "missing_tactical_inputs_must_not_be_imputed_as_observed": True, "no_betting_recommendations_or_stake_logic": True},
    }


def _load_records(path: Path) -> list[dict[str, Any]]:
    try:
        return _horse_records(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError):
        return []


def main() -> dict[str, Any]:
    dataset = _load_records(DATASET_FILE)
    programs = []
    if PROGRAMS_DIR.exists():
        for path in sorted(PROGRAMS_DIR.glob("*.json")):
            programs.extend(_load_records(path))
    report = build_report(dataset, programs)
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "race_shape_evidence_ready": report["race_shape_evidence_ready"], "sources": report["sources"], "combined": report["combined"]}, indent=2, ensure_ascii=False))
    return report


if __name__ == "__main__":
    main()
