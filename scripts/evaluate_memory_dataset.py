#!/usr/bin/env python3
"""Evaluate explicitly labeled retrieval/validation cases from a JSON dataset.

This tool never creates cases or labels. It requires the caller to identify the
dataset as measured or synthetic and records provenance in its output.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src/mnemos_memory'), str(ROOT / 'src/mnemos_reasoning')]
from mnemos_memory.evaluation import RetrievalCase, evaluate_retrieval
from mnemos_memory.model import Episode
from mnemos_reasoning.evaluation import ValidationCase, evaluate_validation


def evaluate_file(path: Path, *, data_kind: str, source: str, seed: int) -> dict:
    payload = json.loads(path.read_text(encoding='utf-8'))
    retrieval_cases = [RetrievalCase(
        episodes=[Episode.from_record(record) for record in case['episodes']],
        current=Episode.from_record(case['current']),
        relevant=set(case['relevant_episode_ids']),
        minimum_similarity=float(case.get('minimum_similarity', 0.55)),
        limit=int(case.get('limit', 5)),
    ) for case in payload.get('retrieval_cases', [])]
    validation_cases = [ValidationCase(
        stored=Episode.from_record(case['stored']),
        current=Episode.from_record(case['current']),
        now=float(case['now']),
        expected_admissible=bool(case['expected_admissible']),
        expected_contradicted=bool(case.get('expected_contradicted', False)),
        expected_stale=bool(case.get('expected_stale', False)),
    ) for case in payload.get('validation_cases', [])]
    if not retrieval_cases and not validation_cases:
        raise ValueError('dataset must contain retrieval_cases and/or validation_cases')
    retrieval = evaluate_retrieval(retrieval_cases)
    validation = evaluate_validation(validation_cases)
    return {
        'report_kind': 'labeled_memory_dataset_evaluation',
        'contains_synthetic_data': data_kind == 'synthetic',
        'data_kind': data_kind,
        'source': source,
        'seed': seed,
        'retrieval': retrieval,
        'validation': validation,
        # Per-dataset annotations for one recorded trial; do not copy one aggregate
        # dataset score into multiple trial rows as if they were independent data.
        'retrieval_precision': retrieval['mean_precision'] if retrieval_cases else None,
        'contradiction_abstention_rate': validation['contradiction_abstention_rate'],
        'stale_memory_reuse_rate': validation['stale_memory_reuse_rate'],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--data-kind', choices=('measured', 'synthetic'), required=True)
    parser.add_argument('--source', required=True, help='Bag, annotation sheet, or fixture identifier.')
    parser.add_argument('--seed', type=int, required=True)
    args = parser.parse_args()
    report = evaluate_file(args.input, data_kind=args.data_kind, source=args.source, seed=args.seed)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(f"Wrote {args.data_kind} labeled-data evaluation to {args.output}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
