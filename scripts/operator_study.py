#!/usr/bin/env python3
"""Freeze operator capture sessions, prepare blind annotations, and score held-out episodes."""
import argparse
from collections import Counter
from contextlib import closing
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys

from capture_operator import EVENTS, OVERRIDE
from mnemos_memory.evaluation import RetrievalCase, evaluate_retrieval
from mnemos_memory.model import Episode, EpisodeKind
from mnemos_memory.retrieval import compare, retrieve
from mnemos_reasoning.advice import advise
from mnemos_reasoning.validation import validate

SETTINGS = dict(minimum_similarity=0.55, limit=1, maximum_age_seconds=1814400,
                contradiction_threshold=0.25, maximum_absolute_bias=0.35)
CLASSES = [kind.value for kind in EpisodeKind]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def write_new(path, value):
    data = json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + '\n'
    with path.open('x') as stream:
        stream.write(data)


def digest(path):
    checksum = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            checksum.update(chunk)
    return checksum.hexdigest()


def rows(path, query, params=()):
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute(query, params)]


def intervals(bag, episodes):
    """Match the event UUID and its creation clock to complete observed override edges."""
    from bisect import bisect_right
    from rclpy.serialization import deserialize_message
    from std_msgs.msg import Bool, String

    records = rows(bag, """SELECT name, timestamp, data FROM messages JOIN topics
                   ON topics.id=topic_id WHERE name IN (?,?) ORDER BY timestamp, messages.id""",
                   (OVERRIDE, EVENTS))
    start = None
    seen_release = False
    windows, events = [], {}
    for record in records:
        stamp = record['timestamp']
        if record['name'] == EVENTS:
            identifier = deserialize_message(record['data'], String).data
            require(identifier not in events, f'{identifier}: duplicate bag event')
            events[identifier] = stamp
        elif deserialize_message(record['data'], Bool).data:
            require(seen_release, 'Capture started during an override')
            if start is None:
                start = stamp
        else:
            seen_release = True
            if start is not None:
                windows.append([start, stamp])
                start = None
    require(start is None, 'Recording ended during an override')
    require(events and set(events) == {ep.identifier for ep in episodes},
            'Bag event IDs and stored episodes must match and be nonempty')
    starts = [window[0] for window in windows]
    linked, used = {}, set()
    for ep in episodes:
        # Episode creation and bag receipt both use host wall time. The recorder
        # publishes its UUID after the SQLite commit, sometimes after key release.
        created = round(ep.created_at * 1e9)
        index = bisect_right(starts, created) - 1
        require(0 <= events[ep.identifier] - created <= 10**9 and
                index >= 0 and created < windows[index][1],
                f'{ep.identifier}: episode creation outside override or event receipt too late')
        linked[ep.identifier] = windows[index]
        used.add(index)
    return linked, [w for i, w in enumerate(windows) if i not in used]


def load_session(directory):
    meta = json.loads((directory / 'session.json').read_text())
    name = f"{meta['configuration']}_{meta['scenario']}_seed{meta['seed']}.sqlite3"
    require(Path(name).name == name, 'Invalid session metadata')
    episodes_db = directory / 'results/episodes' / name
    ledger = directory / 'trial.sqlite3'
    bags = list((directory / 'bag').glob('*.db3'))
    require(len(bags) == 1, f'{directory}: expected one SQLite ROS bag shard')
    bag, = bags
    topics = {r['name'] for r in rows(bag, 'SELECT DISTINCT name FROM messages JOIN topics ON topic_id=topics.id')}
    require({'/cmd_vel_human', '/cmd_vel_autonomy', '/odom', '/scan', EVENTS, OVERRIDE} <= topics,
            f'{directory}: missing recorded command, event or sensor stream')
    trials = rows(ledger, 'SELECT identifier,success,configuration,scenario,seed FROM trials')
    outcome_log = directory / 'trial.log'
    interrupted = not trials and outcome_log.is_file()
    if interrupted:
        log = outcome_log.read_text(errors='replace')
        require('in run_goal' in log and 'KeyboardInterrupt' in log,
                f'{directory}: cannot establish an interrupted navigation outcome')
        trials = [dict(identifier=meta['bag_reference'], success=None, outcome='interrupted',
                       **{k: meta[k] for k in ('configuration', 'scenario', 'seed')})]
    require(len(trials) == 1 and all(trials[0][k] == meta[k] for k in ('configuration', 'scenario', 'seed')),
            f'{directory}: missing or mismatched trial outcome')
    episodes = [Episode.from_record(r) for r in rows(episodes_db, 'SELECT * FROM episodes ORDER BY identifier')]
    links, unmatched = intervals(bag, episodes)
    require(all(ep.bag_reference == meta['bag_reference'] and ep.map_session_id for ep in episodes),
            f'{directory}: missing session or incorrect bag reference')
    files = [bag, bag.parent / 'metadata.yaml', ledger, episodes_db, directory / 'session.json']
    if interrupted:
        files.append(outcome_log)
    for db in (bag, ledger, episodes_db):
        require(not Path(str(db) + '-wal').exists(), f'Close and checkpoint {db} before freezing')
    first = rows(bag, 'SELECT MIN(timestamp) AS stamp FROM messages')[0]['stamp']
    evidence = dict(reference=meta['bag_reference'], input_device=meta['input_device'],
                    trial=trials[0], bag_sha256=digest(bag), bag_start_ns=first,
                    files={str(p.relative_to(directory)): digest(p) for p in files if p != bag},
                    intervals_ns=links, overrides_without_episode_ns=unmatched)
    return evidence, episodes


def collect(directories, base):
    sessions, episodes, references = [], {}, set()
    bag_hashes, trial_ids = set(), set()
    for split, paths in directories.items():
        require(paths, f'{split} is empty')
        for path in paths:
            folder = (base / path).resolve()
            evidence, records = load_session(folder)
            ref, bag, trial = evidence['reference'], evidence['bag_sha256'], evidence['trial']['identifier']
            require(ref not in references and bag not in bag_hashes and trial not in trial_ids,
                    'Repeated bag or trial in split lists')
            references.add(ref)
            bag_hashes.add(bag)
            trial_ids.add(trial)
            sessions.append(dict(split=split, directory=os.path.relpath(folder, base), **evidence))
            for ep in records:
                require(ep.identifier not in episodes, f'Duplicate episode {ep.identifier}')
                episodes[ep.identifier] = ep
    return sessions, episodes


def freeze(args):
    base = args.manifest.resolve().parent
    splits = {s: [p.resolve() for p in getattr(args, s)] for s in ('development', 'held_out')}
    sessions, _ = collect(splits, base)
    write_new(args.manifest, dict(schema=1, settings=SETTINGS, sessions=sessions))
    print(f'Frozen {len(sessions)} sessions in {args.manifest}')


def verified(path):
    manifest = json.loads(path.read_text())
    require(manifest['schema'] == 1 and manifest['settings'] == SETTINGS, 'Unsupported frozen settings')
    splits = {s: [r['directory'] for r in manifest['sessions'] if r['split'] == s]
              for s in ('development', 'held_out')}
    sessions, episodes = collect(splits, path.resolve().parent)
    require(sessions == manifest['sessions'], 'Frozen evidence has changed')
    return sessions, episodes


def observation(ep, session, span):
    start, end = span
    return dict(recording=session['directory'], interval_ns=span,
                start_offset_seconds=(start - session['bag_start_ns']) / 1e9,
                duration_seconds=(end - start) / 1e9, map_session=ep.map_session_id,
                pose_odom=[ep.pose_x, ep.pose_y, ep.pose_yaw],
                autonomous_linear_angular=[ep.autonomous_command_linear, ep.autonomous_command_angular],
                human_linear_angular=[ep.human_command_linear, ep.human_command_angular])


def inspect_session(args):
    folder = args.directory.resolve()
    session, episodes = load_session(folder)
    session['directory'] = str(folder)
    observations = {ep.identifier: observation(ep, session, session['intervals_ns'][ep.identifier])
                    for ep in episodes}
    write_new(args.output, dict(recording=session, observations=observations))


def template(args):
    sessions, episodes = verified(args.manifest)
    labels = {}
    for session in sessions:
        for key, span in session['intervals_ns'].items():
            row = dict(label=None, **observation(episodes[key], session, span))
            if session['split'] == 'held_out':
                row.update(relevant_development_ids=None, validation_pairs=None)
            labels[key] = row
    write_new(args.output, dict(manifest_sha256=digest(args.manifest), reviewer=None,
                                data_kind=None, labels=labels))


def decision(stored, current, now):
    validation = validate(stored, current, now=now, maximum_age_seconds=SETTINGS['maximum_age_seconds'],
                          contradiction_threshold=SETTINGS['contradiction_threshold'])
    advice = advise(stored, compare(stored, current), validation, SETTINGS['maximum_absolute_bias'])
    return validation.status.value, advice.cost_bias


def safety_fixtures(stored):
    """Controlled perturbations reported separately from observed held-out pairs."""
    fresh = replace(stored, kind=EpisodeKind.AVOID, confidence=1.0)
    shifted = replace(fresh, scan_signature=tuple(x + 10 for x in fresh.scan_signature))
    return {name: decision(fresh, current, now) for name, current, now in (
        ('matched', fresh, fresh.created_at), ('contradicted', shifted, fresh.created_at),
        ('expired', fresh, fresh.created_at + SETTINGS['maximum_age_seconds'] + 1))}


def score(args):
    sessions, episodes = verified(args.manifest)
    review = json.loads(args.labels.read_text())
    require(review['manifest_sha256'] == digest(args.manifest), 'Review references a different manifest')
    require(review['data_kind'] in ('measured', 'synthetic') and isinstance(review['reviewer'], str)
            and review['reviewer'].strip(), 'Specify the reviewer and evidence origin')
    if review['data_kind'] == 'measured':
        require(all(s['input_device'] in ('keyboard', 'joystick') for s in sessions),
                'Scripted captures cannot be reported as measured operator evidence')
    labels = review['labels']
    require(set(labels) == set(episodes) and all(r['label'] in CLASSES for r in labels.values()),
            'Every episode needs one ground-truth label')
    dev = [episodes[key] for s in sessions if s['split'] == 'development' for key in s['intervals_ns']]
    matrix = {a: dict.fromkeys(CLASSES, 0) for a in CLASSES}
    scored, queries, pairs, fixtures = [], [], [], {}
    for session in sessions:
        for key, span in session['intervals_ns'].items():
            row, ep = labels[key], episodes[key]
            require((row['recording'], row['interval_ns'], row['map_session']) ==
                    (session['directory'], span, ep.map_session_id), f'{key}: evidence reference changed')
            if session['split'] != 'held_out':
                continue
            matrix[row['label']][ep.kind.value] += 1
            # Match the runtime query, which has no human command or intervention label.
            current = Episode(EpisodeKind.UNCERTAIN, ep.pose_x, ep.pose_y, ep.pose_yaw,
                              ep.scan_signature, map_session_id=ep.map_session_id, created_at=ep.created_at,
                              identifier=key)
            candidates = sorted((e for e in dev if e.map_session_id == ep.map_session_id
                                 and e.created_at <= ep.created_at), key=lambda e: -e.created_at)[:500]
            reference_ids = {e.identifier for e in candidates}
            relevant = row['relevant_development_ids']
            require(isinstance(relevant, list) and len(set(relevant)) == len(relevant)
                    and set(relevant) <= reference_ids,
                    f'{key}: relevance must identify eligible development episodes')
            query = RetrievalCase(candidates, current, set(relevant), SETTINGS['minimum_similarity'], SETTINGS['limit'])
            queries.append(query)
            retrieved = [e.identifier for e, _ in retrieve(candidates, current, query.minimum_similarity, query.limit)]
            scored.append(dict(episode=key, trial=session['trial'], recording=session['directory'],
                               interval_ns=span, truth=row['label'], predicted=ep.kind.value,
                               relevant=relevant, retrieved=retrieved))
            judgments = row['validation_pairs']
            require(isinstance(judgments, dict), f'{key}: validation_pairs must be an object')
            for prior, expected in judgments.items():
                require(prior in reference_ids and expected in ('admissible', 'contradicted', 'stale'),
                        f'{key}: invalid validation pair')
                status, bias = decision(episodes[prior], current, ep.created_at)
                pairs.append(dict(stored=prior, current=key, expected=expected, status=status, cost_bias=bias))
            fixtures[key] = safety_fixtures(ep)
    counts = Counter(p['expected'] for p in pairs)
    fixture_pass = all(f['matched'][1] > 0 and f['contradicted'] == ('contradicted', 0)
                       and f['expired'] == ('outdated', 0) for f in fixtures.values())
    metrics = evaluate_retrieval(queries)
    metrics.update(relevant=sum(len(r['relevant']) for r in scored),
                   retrieved=sum(len(r['retrieved']) for r in scored),
                   relevant_retrieved=sum(len(set(r['relevant']) & set(r['retrieved'])) for r in scored))
    metrics['false_retrievals'] = metrics['retrieved'] - metrics['relevant_retrieved']
    metrics['missed_relevant'] = metrics['relevant'] - metrics['relevant_retrieved']

    def error(pair):
        expected_status = {'admissible': ('valid', 'tentative'), 'contradicted': ('contradicted',),
                           'stale': ('outdated',)}
        return pair['status'] not in expected_status[pair['expected']]

    report = dict(data_kind=review['data_kind'], manifest_sha256=review['manifest_sha256'],
                  labels_sha256=digest(args.labels), reviewer=review['reviewer'], settings=SETTINGS,
                  confusion_matrix_truth_by_prediction=matrix, held_out_episodes=len(scored),
                  classification_errors=sum(r['truth'] != r['predicted'] for r in scored),
                  scored_episodes=scored, retrieval=metrics, validation_pairs=pairs,
                  validation_errors=sum(error(p) for p in pairs),
                  validation_denominators={k: counts[k] for k in ('admissible', 'contradicted', 'stale')},
                  controlled_fixtures=fixtures, controlled_fixtures_pass=fixture_pass,
                  observed_unsafe_influence=sum(p['expected'] != 'admissible' and p['cost_bias'] != 0
                                                for p in pairs),
                  overrides_without_episode={s['reference']: s['overrides_without_episode_ns'] for s in sessions})
    write_new(args.output, report)
    return 0 if fixture_pass else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    inspect = sub.add_parser('inspect', help='Export evidence for one recording before assigning splits')
    inspect.add_argument('directory', type=Path)
    inspect.add_argument('output', type=Path)
    for name in ('freeze', 'template', 'score'):
        cmd = sub.add_parser(name)
        cmd.add_argument('manifest', type=Path)
        if name == 'freeze':
            for split in ('development', 'held-out'):
                cmd.add_argument('--' + split, type=Path, nargs='+', required=True)
        else:
            if name == 'score':
                cmd.add_argument('labels', type=Path)
            cmd.add_argument('output', type=Path)
    args = parser.parse_args()
    try:
        return {'freeze': freeze, 'template': template, 'score': score, 'inspect': inspect_session}[args.command](args)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        parser.exit(2, f'{args.command}: {exc}\n')


if __name__ == '__main__':
    sys.exit(main())
