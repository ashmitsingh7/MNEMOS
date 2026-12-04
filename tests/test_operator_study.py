"""Exercise the capture format using synthetic ROS bags and known independent labels."""
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'scripts'), *(str(ROOT / 'src' / name) for name in
                ('mnemos_reasoning', 'mnemos_memory', 'mnemos_evaluation'))]
from mnemos_memory.model import Episode, EpisodeKind
from mnemos_memory.store import EpisodeStore
from mnemos_evaluation.ledger import TrialLedger, TrialRecord
import operator_study as study

try:
    import rosbag2_py as bag2
except ImportError:
    bag2 = None


def record(directory, reference, seed, *, release=True):
    from geometry_msgs.msg import Twist
    from nav_msgs.msg import Odometry
    from sensor_msgs.msg import LaserScan
    from rclpy.serialization import serialize_message
    from std_msgs.msg import Bool, String

    directory.mkdir()
    config, scenario = 'B_interpretation', 'temporary_blockage'
    (directory / 'session.json').write_text(json.dumps(dict(bag_reference=reference, seed=seed,
        scenario=scenario, configuration=config, input_device='synthetic')))
    collection = directory / 'results/episodes'
    collection.mkdir(parents=True)
    episode = Episode(EpisodeKind.WAIT, 0., 0., 0., (2., 2.), created_at=seed + 0.061,
                      confidence=0.8, map_session_id='lab', identifier=f'ep-{seed}', bag_reference=reference)
    EpisodeStore(collection / f'{config}_{scenario}_seed{seed}.sqlite3').insert(episode)
    ledger = TrialLedger(directory / 'trial.sqlite3')
    ledger.append(TrialRecord(config, scenario, seed == 1, 12., 1., 1, 0, seed=seed))
    writer = bag2.SequentialWriter()
    writer.open(bag2.StorageOptions(uri=str(directory / 'bag'), storage_id='sqlite3'),
                bag2.ConverterOptions('', ''))
    messages = [(study.OVERRIDE, Bool(data=False)), ('/odom', Odometry()), ('/scan', LaserScan()),
                ('/cmd_vel_autonomy', Twist()), (study.OVERRIDE, Bool(data=True)),
                ('/cmd_vel_human', Twist()), (study.EVENTS, String(data=episode.identifier))]
    if release:
        messages.append((study.OVERRIDE, Bool(data=False)))
    topics = set()
    for i, (name, msg) in enumerate(messages, start=1):
        if name not in topics:
            msg_type = type(msg)
            msg_name = f"{msg_type.__module__.split('.')[0]}/msg/{msg_type.__name__}"
            writer.create_topic(bag2.TopicMetadata(0, name, msg_name, 'cdr'))
            topics.add(name)
        writer.write(name, serialize_message(msg), seed * 10**9 + i * 10**7)
    writer.close()


@unittest.skipUnless(bag2, 'source ROS Jazzy for rosbag serialization and storage')
class OperatorStudy(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.dev = self.root / 'dev'
        self.held = self.root / 'held'
        self.manifest = self.root / 'manifest.json'
        self.labels = self.root / 'labels.json'
        record(self.dev, 'dev-bag', 1)

    def freeze(self):
        from argparse import Namespace
        study.freeze(Namespace(manifest=self.manifest, development=[self.dev], held_out=[self.held]))

    def test_score_and_provenance(self):
        from argparse import Namespace
        record(self.held, 'held-bag', 2)
        self.freeze()
        study.template(Namespace(manifest=self.manifest, output=self.labels))
        review = json.loads(self.labels.read_text())
        self.assertIsNone(review['labels']['ep-2']['label'])
        review.update(reviewer='test harness', data_kind='synthetic')
        review['labels']['ep-1']['label'] = 'wait'
        review['labels']['ep-2'].update(label='uncertain', relevant_development_ids=['ep-1'],
                                        validation_pairs={'ep-1': 'admissible'})
        self.labels.write_text(json.dumps(review))
        output = self.root / 'test-report.json'
        args = Namespace(manifest=self.manifest, labels=self.labels, output=output)
        self.assertEqual(study.score(args), 0)
        report = json.loads(output.read_text())
        self.assertEqual(report['data_kind'], 'synthetic')
        self.assertEqual(report['scored_episodes'][0]['trial']['success'], 0)
        self.assertEqual(report['confusion_matrix_truth_by_prediction']['uncertain']['wait'], 1)
        self.assertEqual(report['retrieval']['mean_recall'], 1.)
        self.assertEqual(report['validation_denominators'], dict(admissible=1, contradicted=0, stale=0))
        self.assertTrue(report['controlled_fixtures_pass'])
        review['data_kind'] = 'measured'
        self.labels.write_text(json.dumps(review))
        with self.assertRaisesRegex(ValueError, 'Scripted captures'):
            study.score(args)
        review['data_kind'] = 'synthetic'
        self.labels.write_text(json.dumps(review))
        args.output = self.root / 'replayed.json'
        study.score(args)
        self.assertEqual(output.read_bytes(), args.output.read_bytes())
        with (self.dev / 'session.json').open('a') as stream:
            stream.write('\n')
        with self.assertRaisesRegex(ValueError, 'evidence has changed'):
            study.verified(self.manifest)

    def test_delayed_event_and_interrupted_trial(self):
        bag = next(self.dev.glob('bag/*.db3'))
        with sqlite3.connect(bag) as conn:
            conn.execute('UPDATE messages SET timestamp=timestamp+20000000 WHERE topic_id IN '
                         '(SELECT id FROM topics WHERE name=?)', (study.EVENTS,))
        with sqlite3.connect(self.dev / 'trial.sqlite3') as conn:
            conn.execute('DELETE FROM trials')
        (self.dev / 'trial.log').write_text('in run_goal\nKeyboardInterrupt\n')
        evidence, _ = study.load_session(self.dev)
        self.assertIsNone(evidence['trial']['success'])
        self.assertEqual(evidence['trial']['outcome'], 'interrupted')
        self.assertEqual(evidence['intervals_ns']['ep-1'], [1050000000, 1080000000])

    def test_copied_bag_rejected(self):
        shutil.copytree(self.dev, self.held)
        with self.assertRaisesRegex(ValueError, 'Repeated bag'):
            self.freeze()

    def test_clipped_override_rejected(self):
        record(self.held, 'held-bag', 2, release=False)
        with self.assertRaisesRegex(ValueError, 'ended during an override'):
            self.freeze()
