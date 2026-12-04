#!/usr/bin/env python3
"""Run the Step 5 capture and scoring pipeline on two scripted Gazebo trials."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

SCRIPTS = Path(__file__).resolve().parent


def run(script, *args):
    subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='Fresh directory for both bags, split and reports')
    parser.add_argument('--domain', type=int, default=82)
    args = parser.parse_args()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    # Fixed before either trial. The development maneuver turns away from a blockage.
    # The held-out maneuver deliberately waits during autonomous forward motion.
    dev, held = root / 'development', root / 'held-out'
    for path, seed, command in ((dev, 506, 'turn'), (held, 507, 'wait')):
        run('capture_operator.py', path, '--seed', seed, '--scripted-check', command,
            '--domain', args.domain)
    manifest, labels, report = root / 'manifest.json', root / 'labels.json', root / 'report.json'
    run('operator_study.py', 'freeze', manifest, '--development', dev, '--held-out', held)
    run('operator_study.py', 'template', manifest, labels)
    review = json.loads(labels.read_text())
    review.update(data_kind='synthetic', reviewer='predeclared scripted maneuver')
    for row in review['labels'].values():
        if row['recording'] == dev.name:
            row['label'] = 'avoid'
        else:
            row.update(label='wait', relevant_development_ids=[], validation_pairs={})
    labels.write_text(json.dumps(review, indent=2, sort_keys=True) + '\n')
    run('operator_study.py', 'score', manifest, labels, report)
    repeat = root / 'repeat.json'
    run('operator_study.py', 'score', manifest, labels, repeat)
    if repeat.read_bytes() != report.read_bytes():
        raise ValueError('Repeated scoring changed the report')
    metrics = json.loads(report.read_text())
    print(f"Synthetic check passed. {metrics['held_out_episodes']} held-out episodes, "
          f"{metrics['classification_errors']} classification errors. Report saved in {report}")


if __name__ == '__main__':
    main()
