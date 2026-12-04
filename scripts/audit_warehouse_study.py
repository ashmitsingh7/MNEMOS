#!/usr/bin/env python3
"""Check Step 6 evidence against the manifest after the warehouse runner releases its lock."""
import argparse
import fcntl
import json
from pathlib import Path

from warehouse_study import checksum, key, manifest, read_rows, save, status


def audit(study):
    protocol = json.loads((study / 'protocol.json').read_text())
    changed = [name for name, digest in protocol['hashes'].items()
               if not (study / name).is_file() or checksum(study / name) != digest]
    summary = status(study)
    ledger = {key(row): row for row in read_rows(study / 'trials.sqlite3', 'SELECT * FROM trials')}
    unmatched = []
    verified = 0
    for index, spec in enumerate(manifest(study), 1):
        identity = key(spec)
        if identity not in ledger:
            continue
        config, scenario, seed = identity
        group = study / 'attempts' / f'{index:03}-{config}-{scenario}-{seed}'
        matching = []
        for db in sorted(group.glob('*/outcome.sqlite3')):
            if read_rows(db, 'SELECT * FROM trials') == [ledger[identity]]:
                matching.append(str(db.relative_to(study)))
        if len(matching) == 1:
            verified += 1
        else:
            unmatched.append(dict(configuration=config, scenario=scenario, seed=seed, matches=matching))
    return dict(revision=protocol['revision'], summary=summary, verified_trial_records=verified,
                changed_frozen_files=changed, unmatched_records=unmatched,
                step6_pass=summary['complete'] and not changed and verified == summary['planned'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study', type=Path)
    args = parser.parse_args()
    # The lock waits for the existing runner and keeps the audit snapshot consistent.
    with (args.study / 'run.lock').open('r') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        report = audit(args.study)
        save(args.study / 'step6-audit.json', report)
    print(json.dumps(report, indent=2))
    return 0 if report['step6_pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
