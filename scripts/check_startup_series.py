#!/usr/bin/env python3
"""Check the three-seed startup regression specified in plan.md."""
import argparse
import math
from pathlib import Path
import re
import sqlite3


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('series', type=Path, help='fresh run directory containing startup.sqlite3 and results/runtime_logs')
    directory = parser.parse_args().series
    database = directory / 'startup.sqlite3'
    if not database.is_file():
        print(f'FAIL missing trial ledger {database}')
        return 1
    passed = True
    with sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True) as db:
        for seed in (233, 244, 245):
            rows = db.execute(
                'SELECT success, duration_seconds, collision_observed, collision_events FROM trials '
                'WHERE configuration=? AND scenario=? AND seed=?',
                ('A_baseline', 'temporary_blockage', seed)).fetchall()
            log = directory / 'results/runtime_logs' / f'A_baseline_temporary_blockage_seed{seed}.log'
            content = log.read_text() if log.is_file() else ''
            poses = re.findall(r'Name: mnemos\s+- Pose \[ XYZ \(m\) \] \[ RPY \(rad\) \]:\s+'
                               r'\[([^\]]+)\]', content)
            if len(rows) != 1 or len(poses) != 1 or content.count('Trial start:') != 1:
                print(f'FAIL seed={seed} trials={len(rows)} poses={len(poses)}; expected one attempt')
                passed = False
                continue
            success, seconds, observed, collisions = rows[0]
            x, y, _ = map(float, poses[0].split())
            error = math.hypot(x - 1.8, y - 0.1)
            ok = success == observed == 1 and collisions == 0 and 0 < seconds <= 45 and error <= 0.25
            passed &= ok
            print(f'{"PASS" if ok else "FAIL"} seed={seed} success={success} seconds={seconds:.2f} '
                  f'error_m={error:.3f} observed={observed} collisions={collisions}')
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
