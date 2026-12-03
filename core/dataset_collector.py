"""Selection of validated candidates; raw CSV rows, no ML preprocessing."""
import csv
import json
from math import isfinite
from pathlib import Path
from .config import ML_DATASET_COLUMNS
from .ml_features import extract_static_features, extract_candidate_features


def select_pbc(candidates):
    if not candidates:
        return {}
    indices = set(range(14, len(candidates), 15))
    indices.update((min(range(len(candidates)), key=lambda i: candidates[i]['score']),
                    max(range(len(candidates)), key=lambda i: candidates[i]['score'])))
    return {i+1: candidates[i] for i in sorted(indices)}


def selected_candidates(result):
    """Deduplicate identical packed layouts within one order, across algorithms."""
    opt = result.get('optimization_candidates', {})
    groups = (('PBC', select_pbc(result.get('candidates', []))),
              ('HC', opt.get('HC_dataset_candidates', {})),
              ('SA', opt.get('SA_dataset_candidates', {})))
    seen = set()
    for stage, group in (*groups, ('FINAL', {0: result.get('best_candidate')})):
        for number, candidate in group.items():
            if candidate is None:
                continue
            key = json.dumps([candidate['modules'], candidate['conveyors']], sort_keys=True)
            if key not in seen:
                seen.add(key)
                yield stage, number, candidate


def collect_rows(engine, result):
    """Collect 49-column rows from the current prepared order and run result."""
    static = extract_static_features(engine)
    rows = []
    for stage, number, candidate in selected_candidates(result):
        features = extract_candidate_features(engine, candidate, static_features=static)
        row = {'Number': len(rows)+1, **features, 'Score': candidate['score']}
        if tuple(row) != ML_DATASET_COLUMNS or any(not isfinite(v) for v in row.values() if isinstance(v, (int, float))):
            raise ValueError(f'Invalid dataset row: {stage} {number}')
        rows.append(row)
    return rows


def write_rows(path, rows):
    """Write a standalone CSV for one run; never silently overwrite existing data."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=ML_DATASET_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return path
