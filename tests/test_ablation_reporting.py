from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src/mnemos_evaluation'))
sys.path.insert(0, str(ROOT / 'experiments/runners'))

from mnemos_evaluation.ledger import TrialLedger, TrialRecord
from mnemos_evaluation.report import paired_difference
from ablation_runner import trial_matrix, write_manifest


class TestAblationReporting(unittest.TestCase):
    def test_manifest_is_complete_and_marks_rows_planned(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / 'planned.csv'
            count = write_manifest(trial_matrix([3, 9]), destination)
            self.assertEqual(count, 4 * 4 * 2)
            content = destination.read_text()
            self.assertIn('status', content.splitlines()[0])
            self.assertNotIn('success', content.splitlines()[0])
            self.assertTrue(all(row.endswith(',planned') for row in content.splitlines()[1:]))

    def test_seeded_trials_pair_and_unknown_collisions_stay_unknown(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = TrialLedger(Path(directory) / 'trials.sqlite3')
            ledger.append(TrialRecord('A_baseline', 'familiar_clear', True, 10, 5, 0, 0,
                                      seed=7, collision_observed=False))
            ledger.append(TrialRecord('D_validated_memory', 'familiar_clear', True, 8, 4, 0, 0,
                                      seed=7, collision_observed=False))
            paired = paired_difference(ledger, 'A_baseline', 'D_validated_memory',
                                       'familiar_clear', 'duration_seconds')
            self.assertEqual(paired['matched_seeds'], 1)
            self.assertEqual(paired['mean_difference'], -2)
            summary = ledger.summary('A_baseline', 'familiar_clear')
            self.assertEqual(summary['collision_observed_trials'], 0)

    def test_duplicate_seed_and_nonfinite_measurements_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = TrialLedger(Path(directory) / 'trials.sqlite3')
            row = TrialRecord('A_baseline', 'familiar_clear', False, 1, 0, 0, 0, seed=1)
            ledger.append(row)
            with self.assertRaises(ValueError):
                ledger.append(row)
            with self.assertRaises(ValueError):
                ledger.append(TrialRecord('A_baseline', 'familiar_clear', True, float('inf'), 0, 0, 0))


if __name__ == '__main__':
    unittest.main()
