#!/usr/bin/env python3
"""Execute and audit the frozen Step 9 A-D hard-scenario comparison."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import sqlite3
import subprocess
import sys
from uuid import uuid4

import yaml

from hard_scenario_study import key, rows, sha256
from prepare_scenario_world import HARD_SCENARIOS
from run_seeded_trial import ROOT, terminate_group

sys.path.insert(0, str(ROOT / 'src/mnemos_evaluation'))
from mnemos_evaluation.ledger import TrialLedger, TrialRecord
from mnemos_evaluation.paired_statistics import paired_comparison

PROTOCOL = ROOT / 'experiments/protocols/mnemos_hard_scenarios.yaml'
CONFIGS = ('A_baseline', 'B_interpretation', 'C_episodic_memory', 'D_validated_memory')
SEEDS = tuple(range(2001, 2021))
METRICS = ('success', 'duration_seconds', 'path_length_meters', 'minimum_clearance_meters',
           'near_miss_count', 'replan_count', 'recovery_behavior_count', 'collision_events')


def frozen_protocol() -> dict:
    protocol = yaml.safe_load(PROTOCOL.read_text())
    if protocol.get('status') != 'frozen' or protocol.get('scope') != 'simulation only, one warehouse map':
        raise ValueError('Step 9 protocol is not frozen with the declared simulation scope')
    kept = tuple(protocol.get('kept_scenarios', ()))
    primaries = protocol['scored'].get('primary_metrics', {})
    if not kept or len(set(kept)) != len(kept) or any(s not in HARD_SCENARIOS for s in kept):
        raise ValueError('kept scenarios are missing, duplicated, or unknown')
    if set(primaries) != set(kept) or any(metric not in METRICS for metric in primaries.values()):
        raise ValueError('exactly one supported primary metric is required per kept scenario')
    if tuple(protocol['scored']['configurations']) != CONFIGS or protocol['scored']['seeds'] != [2001, 2020]:
        raise ValueError('scored configurations or seed range changed')
    if not (ROOT / protocol['nav2_params']).is_file():
        raise ValueError('frozen Nav2 profile is missing')
    if protocol['metrics']['near_miss_threshold_meters'] <= 0 or protocol['scored']['goal_timeout_seconds'] <= 0:
        raise ValueError('frozen metric threshold and goal timeout must be positive')
    return protocol


def frozen_revision(require_head: bool = False) -> str:
    tag = subprocess.check_output(['git', '-C', ROOT, 'rev-parse', 'step9-protocol-frozen^{commit}'], text=True).strip()
    if require_head:
        head = subprocess.check_output(['git', '-C', ROOT, 'rev-parse', 'HEAD'], text=True).strip()
        if tag != head or subprocess.check_output(['git', '-C', ROOT, 'status', '--porcelain']):
            raise ValueError('scored trials require the clean tagged protocol revision')
    return tag


def manifest(protocol: dict, order_seed: int) -> list[dict]:
    specs = [dict(configuration=c, scenario=s, seed=seed)
             for s in protocol['kept_scenarios'] for seed in SEEDS for c in CONFIGS]
    random.Random(order_seed).shuffle(specs)
    return specs


def input_paths(protocol: dict) -> list[Path]:
    paths = [PROTOCOL, ROOT / protocol['map'], ROOT / 'src/mnemos_simulation/maps/warehouse.pgm',
             ROOT / 'src/mnemos_simulation/worlds/warehouse.sdf',
             ROOT / 'src/mnemos_simulation/worlds/mnemos_robot.sdf',
             ROOT / protocol['nav2_params'],
             ROOT / 'src/mnemos_bringup/launch/full_system.launch.py',
             ROOT / 'src/mnemos_bringup/launch/navigation.launch.py',
             ROOT / 'scripts/prepare_scenario_world.py', ROOT / 'scripts/run_seeded_trial.py',
             ROOT / 'scripts/run_nav2_goals.py', ROOT / 'scripts/hard_scenario_scored.py',
             ROOT / 'src/mnemos_evaluation/mnemos_evaluation/ledger.py',
             ROOT / 'src/mnemos_evaluation/mnemos_evaluation/navigation_metrics.py',
             ROOT / 'src/mnemos_evaluation/mnemos_evaluation/paired_statistics.py']
    for scenario in protocol['kept_scenarios']:
        paths.extend(sorted((ROOT / 'experiments/fixtures/hard_scenarios' / scenario).glob('*.json')))
    return paths


def initialize(output: Path, order_seed: int) -> None:
    if output.exists():
        raise ValueError('scored output must be a fresh directory')
    protocol = frozen_protocol()
    revision = frozen_revision(require_head=True)
    prior = ROOT / protocol['memory']['prior_path']
    if not prior.is_file():
        raise ValueError(f'commissioning prior missing: {prior}')
    output.mkdir(parents=True)
    meta = dict(kind='scored_step9_study', git_revision=revision, order_seed=order_seed,
                protocol_sha256=sha256(PROTOCOL), prior_path=str(prior.resolve()),
                prior_sha256=sha256(prior), simulations_only=True,
                input_hashes={str(p.relative_to(ROOT)): sha256(p) for p in input_paths(protocol)})
    (output / 'metadata.json').write_text(json.dumps(meta, indent=2)+'\n')
    (output / 'manifest.json').write_text(json.dumps(manifest(protocol,order_seed),indent=2)+'\n')


def verify(output: Path, order_seed: int, require_head: bool = False) -> tuple[dict,list[dict],Path]:
    protocol = frozen_protocol()
    revision = frozen_revision(require_head=require_head)
    meta = json.loads((output/'metadata.json').read_text())
    if meta['kind']!='scored_step9_study' or meta['git_revision']!=revision or meta['order_seed']!=order_seed:
        raise ValueError('scored run metadata does not match the frozen revision/order')
    if sha256(PROTOCOL)!=meta['protocol_sha256'] or any(sha256(ROOT/name)!=digest
            for name,digest in meta['input_hashes'].items()):
        raise ValueError('frozen study input changed')
    prior=Path(meta['prior_path'])
    if sha256(prior)!=meta['prior_sha256']:
        raise ValueError('commissioning prior changed')
    specs=json.loads((output/'manifest.json').read_text())
    if specs!=manifest(protocol,order_seed):
        raise ValueError('scored manifest changed')
    return protocol,specs,prior


def run(output: Path, order_seed: int, domain: int) -> None:
    protocol,specs,prior=verify(output,order_seed,require_head=True)
    ledger=TrialLedger(output/'trials.sqlite3')
    known={key(row) for row in rows(output/'trials.sqlite3')}
    for index,spec in enumerate(specs,1):
        group=output/'attempts'/f'{index:03}-{spec["scenario"]}-{spec["configuration"]}-{spec["seed"]}'
        existing=[row for attempt in sorted(group.glob('attempt-*')) for row in rows(attempt/'outcome.sqlite3')]
        if len(existing)>1:
            raise ValueError(f'duplicate scored outcome: {group}')
        if not existing:
            number=len(list(group.glob('attempt-*')))+1
            if number>2:
                raise RuntimeError(f'two infrastructure attempts without outcome: {group}')
            attempt=group/f'attempt-{number}'
            attempt.mkdir(parents=True)
            fixture=ROOT/'experiments/fixtures/hard_scenarios'/spec['scenario']
            cmd=[sys.executable,str(ROOT/'scripts/run_seeded_trial.py'),
                 '--environment','warehouse','--map-session-id','warehouse-v1','--headless',
                 '--configuration',spec['configuration'],'--scenario',spec['scenario'],
                 '--seed',str(spec['seed']),'--map',str(ROOT/protocol['map']),
                 '--nav2-params',str(ROOT/protocol['nav2_params']),
                 '--goal',str(fixture/'goal.json'),'--initial-pose','0','0','0',
                 '--database',str(attempt/'outcome.sqlite3'),'--goal-timeout',
                 str(protocol['scored']['goal_timeout_seconds']),
                 '--near-miss-threshold',str(protocol['metrics']['near_miss_threshold_meters'])]
            if spec['configuration'] in ('C_episodic_memory','D_validated_memory'):
                cmd += ['--prior-episodes-db',str(prior)]
            env=dict(os.environ,ROS_DOMAIN_ID=str(domain),GZ_PARTITION=f'step9-{uuid4()}',
                     ROS_AUTOMATIC_DISCOVERY_RANGE='LOCALHOST',ROS_LOG_DIR=str(attempt/'ros_logs'))
            print(f'{index}/{len(specs)} scored {spec}',flush=True)
            with (attempt/'runner.log').open('w') as log:
                child=subprocess.Popen(cmd,cwd=attempt,env=env,stdout=log,
                                       stderr=subprocess.STDOUT,start_new_session=True)
                try:code=child.wait(timeout=360)
                except subprocess.TimeoutExpired:
                    terminate_group(child);code=124
            (attempt/'exit.json').write_text(json.dumps({'returncode':code})+'\n')
            existing=rows(attempt/'outcome.sqlite3')
        if existing:
            if len(existing)!=1 or key(existing[0])!=key(spec):
                raise ValueError(f'scored outcome identity mismatch: {group}')
            if key(spec) not in known:
                ledger.append(TrialRecord(**existing[0]))
                known.add(key(spec))
        (output/'progress.json').write_text(json.dumps({'planned':len(specs),'measured':len(known),
            'remaining':len(specs)-len(known)},indent=2)+'\n')
    if len(known)!=len(specs):
        raise RuntimeError('scored matrix incomplete; inspect attempt logs')


def audit(output: Path, order_seed: int) -> dict:
    _,specs,_=verify(output,order_seed)
    ledger=rows(output/'trials.sqlite3')
    measured={key(row):row for row in ledger}
    if len(measured)!=len(ledger):raise ValueError('duplicate central ledger rows')
    matches=[]
    for index,spec in enumerate(specs,1):
        group=output/'attempts'/f'{index:03}-{spec["scenario"]}-{spec["configuration"]}-{spec["seed"]}'
        found=[row for attempt in group.glob('attempt-*') for row in rows(attempt/'outcome.sqlite3')]
        matches.append(len(found)==1 and key(found[0])==key(spec) and measured.get(key(spec))==found[0])
    result={'kind':'scored_step9_audit','planned':len(specs),'ledger_rows':len(ledger),
            'reconciled':sum(matches),'complete':len(ledger)==len(specs) and all(matches)}
    (output/'audit.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


def summarize(output: Path, order_seed: int) -> dict:
    protocol,specs,_=verify(output,order_seed)
    checked=audit(output,order_seed)
    if not checked['complete']:raise ValueError('scored audit incomplete')
    all_rows=rows(output/'trials.sqlite3')
    analyses={}
    all_metric_analyses={}
    for scenario in protocol['kept_scenarios']:
        metric=protocol['scored']['primary_metrics'][scenario]
        a={int(r['seed']):r for r in all_rows if r['scenario']==scenario and r['configuration']=='A_baseline'}
        d={int(r['seed']):r for r in all_rows if r['scenario']==scenario and r['configuration']=='D_validated_memory'}
        pair_seeds=sorted(set(a)&set(d))
        all_metric_analyses[scenario]={}
        for candidate in METRICS:
            observed=[seed for seed in pair_seeds
                      if a[seed][candidate] is not None and d[seed][candidate] is not None
                      and (candidate != 'collision_events' or
                           (a[seed]['collision_observed'] and d[seed]['collision_observed']))
                      and (candidate != 'near_miss_count' or
                           (a[seed]['minimum_clearance_meters'] is not None and
                            d[seed]['minimum_clearance_meters'] is not None))]
            result=paired_comparison([float(a[s][candidate]) for s in observed],
                                     [float(d[s][candidate]) for s in observed],
                                     seed=order_seed+sum(map(ord,scenario+candidate))) if observed else None
            all_metric_analyses[scenario][candidate]={
                'observed_pairs':len(observed),'missing_metric_pairs':len(pair_seeds)-len(observed),
                'analysis':result}
        primary=all_metric_analyses[scenario][metric]
        analyses[scenario]={'primary_metric':metric,'matched_seeds':pair_seeds,
                            **primary}
    summary={'kind':'scored_step9_report','scope':'simulation only, one warehouse map',
             'protocol_revision':frozen_revision(),
             'audit':checked,'primary_analyses':analyses,
             'all_paired_metrics_exploratory_except_primary':all_metric_analyses,
             'outcomes':[{k:r[k] for k in ('configuration','scenario','seed','success','duration_seconds',
                                          'path_length_meters','minimum_clearance_meters','near_miss_count',
                                          'replan_count','recovery_behavior_count','collision_events',
                                          'collision_observed','identifier')} for r in all_rows],
             'memory_source':'scripted commissioning episode; human interpretation accuracy not measured'}
    (output/'report.json').write_text(json.dumps(summary,indent=2)+'\n')
    with (output/'outcomes.csv').open('w',newline='') as stream:
        fields=list(summary['outcomes'][0])
        writer=csv.DictWriter(stream,fieldnames=fields)
        writer.writeheader();writer.writerows(summary['outcomes'])
    plot_paired_metrics(summary, output/'paired_differences.png')
    return summary


def plot_paired_metrics(summary: dict, destination: Path) -> None:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    scenarios=list(summary['primary_analyses'])
    fig,axes=plt.subplots(2,4,figsize=(15,7),layout='constrained')
    for ax,metric in zip(axes.flat,METRICS):
        for index,scenario in enumerate(scenarios):
            item=summary['all_paired_metrics_exploratory_except_primary'][scenario][metric]['analysis']
            if item is None:continue
            mean=item['mean_difference_D_minus_A']
            low,high=item['bootstrap_mean_difference_95pct_CI']
            color='#007f7a' if summary['primary_analyses'][scenario]['primary_metric']==metric else '#787f89'
            ax.plot([low,high],[index,index],color=color,linewidth=2)
            ax.plot(mean,index,'o',color=color)
        ax.axvline(0,color='black',linewidth=0.8)
        ax.set_title(metric.replace('_',' '))
        ax.set_yticks(range(len(scenarios)),scenarios,fontsize=8)
        ax.set_xlabel('D - A; paired bootstrap 95% CI')
    fig.suptitle('MNEMOS Step 9: paired differences on one simulated warehouse map')
    fig.savefig(destination,dpi=150)
    plt.close(fig)


def publish(output: Path, order_seed: int, destination: Path) -> dict:
    """Publish compact per-trial records after the local scored audit reconciles."""
    if destination.exists():
        raise ValueError('published result directory must be fresh')
    summary=summarize(output,order_seed)
    _,specs,prior=verify(output,order_seed)
    destination.mkdir(parents=True)
    (destination/'records').mkdir()
    for name in ('metadata.json','manifest.json','outcomes.csv','report.json','paired_differences.png'):
        shutil.copy2(output/name,destination/name)
    shutil.copy2(PROTOCOL,destination/'protocol.yaml')
    shutil.copy2(prior,destination/'scripted_prior.sqlite3')
    records={}
    for index,spec in enumerate(specs,1):
        group=output/'attempts'/f'{index:03}-{spec["scenario"]}-{spec["configuration"]}-{spec["seed"]}'
        found=[row for attempt in group.glob('attempt-*') for row in rows(attempt/'outcome.sqlite3')]
        if len(found)!=1 or key(found[0])!=key(spec):
            raise ValueError(f'publish audit mismatch: {group}')
        name=f'{spec["scenario"]}-{spec["configuration"]}-{spec["seed"]}.json'
        record=destination/'records'/name
        record.write_text(json.dumps(found[0],indent=2)+'\n')
        records[name]=sha256(record)
    shutil.copy2(output/'trials.sqlite3',destination/'trials.sqlite3')
    audit_record={'kind':'scored_step9_published_audit',**summary['audit'],
                  'record_sha256':records,'ledger_sha256':sha256(destination/'trials.sqlite3'),
                  'protocol_sha256':sha256(destination/'protocol.yaml'),
                  'prior_sha256':sha256(destination/'scripted_prior.sqlite3')}
    (destination/'audit.json').write_text(json.dumps(audit_record,indent=2)+'\n')
    return audit_record


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('start','resume','status','report','publish'))
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--seed',type=int,required=True,help='Frozen trial-order seed; simulator seeds are 2001-2020.')
    parser.add_argument('--domain',type=int,default=106)
    parser.add_argument('--publish-dir',type=Path,default=ROOT/'results/hard-scenarios')
    args=parser.parse_args();output=args.output.resolve()
    if args.action=='start':initialize(output,args.seed);run(output,args.seed,args.domain)
    elif args.action=='resume':run(output,args.seed,args.domain)
    elif args.action=='status':
        _,specs,_=verify(output,args.seed)
        print(json.dumps({'planned':len(specs),'measured':len(rows(output/'trials.sqlite3'))},indent=2))
    elif args.action=='report':print(json.dumps(summarize(output,args.seed),indent=2))
    else:print(json.dumps(publish(output,args.seed,args.publish_dir.resolve()),indent=2))
    return 0

if __name__=='__main__':raise SystemExit(main())
