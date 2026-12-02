import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src/mnemos_memory'))
from mnemos_memory.model import Episode, EpisodeKind

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'evaluate_memory_dataset', ROOT / 'scripts/evaluate_memory_dataset.py')
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


class TestMemoryDatasetEvaluator(unittest.TestCase):
    def test_labeled_cases_keep_provenance_and_metric_names(self):
        stored = Episode(EpisodeKind.AVOID, 0, 0, 0, (1.0, 1.0, 1.0),
                          confidence=0.9, created_at=100.0)
        changed = Episode(EpisodeKind.UNCERTAIN, 0, 0, 0, (9.0, 9.0, 9.0),
                          created_at=100.0)
        payload = {
            'retrieval_cases': [{
                'episodes': [stored.to_record()], 'current': stored.to_record(),
                'relevant_episode_ids': [stored.identifier],
            }],
            'validation_cases': [{
                'stored': stored.to_record(), 'current': changed.to_record(), 'now': 100.0,
                'expected_admissible': False, 'expected_contradicted': True,
                'expected_stale': True,
            }],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'labeled.json'
            path.write_text(json.dumps(payload))
            report = module.evaluate_file(path, data_kind='synthetic', source='unit-fixture', seed=9)
        self.assertTrue(report['contains_synthetic_data'])
        self.assertEqual(report['retrieval_precision'], 1.0)
        self.assertEqual(report['contradiction_abstention_rate'], 1.0)
        self.assertEqual(report['stale_memory_reuse_rate'], 0.0)


if __name__ == '__main__':
    unittest.main()
