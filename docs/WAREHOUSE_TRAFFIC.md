# Changing warehouse traffic

The warehouse simulation includes two optional traffic cases beyond the frozen 320-trial ablation. Both use a box-shaped cart with a lidar-visible collision body and a contact sensor. A separate controller starts when Nav2 first publishes a nonzero autonomous velocity and updates the cart using Gazebo's world pose service. Positions are logged against simulation time.

| Scenario | Cart movement |
| --- | --- |
| `moving_traffic` | At x = 1.6 m, crosses the center aisle from y = −0.9 to +0.9 m over three simulated seconds, then parks at the side. |
| `aisle_reopening` | Blocks the center of the aisle at (1.6, 0) m for seven simulated seconds, then moves to y = 0.9 m. |

From a sourced ROS 2 Jazzy workspace, run each scenario in a fresh directory so the trial ledger and logs are kept separate.

```bash
repo=$PWD
mkdir -p results/local
for scenario in moving_traffic aisle_reopening; do
  trial_dir=$(mktemp -d "$repo/results/local/$scenario-XXXXXX")
  (
    cd "$trial_dir" || exit 1
    python3 "$repo/scripts/run_seeded_trial.py" \
      --environment warehouse --configuration A_baseline \
      --scenario "$scenario" --seed 4101 \
      --map "$repo/src/mnemos_simulation/maps/warehouse.yaml" \
      --goal "$repo/experiments/fixtures/warehouse/goal.json" \
      --initial-pose 0 0 0 --headless --goal-timeout 90 \
      --database trial.sqlite3
  )
done
```

Read `trial.sqlite3` for goal success and contact observations. The cart positions are in `results/runtime_logs/traffic_<scenario>_seed<seed>.jsonl`. Each line includes the simulated timestamp and x/y position. The navigation launch log is saved alongside it. The trial runner checks that the controller remained active and produced a trace.

## Verified runs

| Trial | Navigation | Contact sensing | Collision events |
| --- | --- | --- | ---: |
| Moving cart, seed 4103 | Goal reached after 30.92 s and 3.85 m | Active | 0 |
| Aisle reopening, seed 4102 | Goal reached after 30.45 s and 3.56 m | Active | 0 |
| Initial repeated-crossing stress run, seed 4101 | Nav2 aborted after 67.26 s | Active | 13 |

The repeated-crossing run is retained under `results/local/traffic-crossing-4101`. It showed that a cart cycling through the robot's route could repeatedly make contact. The current moving-cart schedule makes one crossing and parks to the side. Future traffic policies need explicit right-of-way, pedestrian clearance and near-miss tests before using repeated crossings.
