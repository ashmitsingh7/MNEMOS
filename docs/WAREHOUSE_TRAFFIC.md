# Changing warehouse traffic

The warehouse simulation includes two optional traffic cases beyond the frozen 320-trial ablation. Both use a box-shaped cart with a lidar-visible collision body and a contact sensor. A separate controller starts when Nav2 first publishes a nonzero autonomous velocity and updates the cart using Gazebo's world pose service. Positions are logged against simulation time.

| Scenario | Cart movement |
| --- | --- |
| `moving_traffic` | At x = 1.6 m, crosses the center aisle from y = −0.9 to +0.9 m, then parks at the side. |
| `aisle_reopening` | Blocks the center of the aisle at (1.6, 0) m for seven simulated seconds, then moves to y = 0.9 m. |
| `repeated_traffic` | Alternates across the center aisle; the default schedule makes three crossings. |

The traffic cart yields when its next movement would pass within 0.9 m of the robot center, using fresh odometry from the simulation. It waits at the aisle edge when the robot can reach the conflict zone first. If already in the aisle, it retreats toward the side away from the robot before retrying. Stale odometry pauses the cart. The controller records its actual pose, robot pose, center clearance, and each yield decision. It moves in approximately 0.1 s simulation-time increments. The robot's Nav2 collision monitor also has a 0.55 m stop zone and a 0.9 m slowdown zone around its base, in addition to the existing footprint approach check. This simulates an externally coordinated cart with right-of-way rules; it is not a claim that the AMR can safely handle an uncooperative cart.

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

The repeated-crossing run is retained under `results/local/traffic-crossing-4101`. It showed that a cart cycling through the robot's route could repeatedly make contact. The current single crossing parks to the side. The `repeated_traffic` policy pauses the cart when the robot has right-of-way; the paired study below evaluates that policy separately from the frozen Step 6 experiment.

## Paired traffic study

`traffic_study.py` freezes six traffic profiles and pairs the same seed in baseline navigation and validated memory. The profiles vary cart speed (0.35–0.7 m/s), crossing delay (0.4–1.5 s), number of crossings (3–5), blocked-aisle duration (4–10 s), and cart height. The 0.18 m cart is below the robot's 0.25 m lidar plane, testing reduced lidar visibility while the externally coordinated cart still yields using odometry. It must not be interpreted as proof of safe autonomous avoidance of an unseen obstacle.

```bash
source /opt/ros/jazzy/setup.bash
source install/setup.bash
python3 scripts/traffic_study.py freeze results/local/traffic-study --seeds 4201 4202 4203
python3 scripts/traffic_study.py run results/local/traffic-study --domain 93
python3 scripts/traffic_study.py report results/local/traffic-study > results/local/traffic-study/final-report.json
```

The study keeps one ledger and traffic trace per attempt. `report.json` lists every outcome and paired duration difference. `safety_pass` requires observed contact sensing, zero contact events, and at least 0.70 m sampled center distance; a separate 0.80 m threshold counts near-miss episodes. The trace also records Nav2 collision-monitor action and odometry speed, so the report can count stop events and measure distance from a stop command to observed zero speed. A null stop distance means that no complete stop was observed. `repeated_coverage_complete` requires at least two observed direction changes before the trial ends. A failed trial stays in the report. These are simulation checks, not certified safety distances. Trials run sequentially with separate ROS and Gazebo partitions and frozen input hashes.

## Frozen two-seed result

The first paired matrix used seeds 4202 and 4203 on revision `17e91ba`. The [published protocol](../results/traffic-study/protocol.json), [report](../results/traffic-study/report.json), individual SQLite ledgers, cart traces, and [prior database](../results/traffic-study/inputs/prior.sqlite3) are in `results/traffic-study/`. Re-running `python3 scripts/traffic_study.py report results/traffic-study` reproduces the report data.

| Profile | Goals reached | Contacts | Minimum sampled center distance | Runs with at least two full crossings |
| --- | ---: | ---: | ---: | ---: |
| Reopening, 10 s | 4 / 4 | 0 | 0.813 m | n/a |
| Reopening, 4 s | 4 / 4 | 0 | 0.860 m | n/a |
| Dense crossing | 4 / 4 | 0 | 0.908 m | 4 / 4 |
| Fast crossing | 4 / 4 | 0 | 0.901 m | 4 / 4 |
| Low cart | 4 / 4 | 0 | 0.929 m | 4 / 4 |
| Nominal crossing | 4 / 4 | 0 | 0.891 m | 0 / 4 |

All 24 trials observed contact sensing and reached the goal. The minimum across the matrix was 0.813 m; there were no sampled center distances below the 0.80 m near-miss threshold. Five collision-monitor stop events occurred in the reopening profiles, with observed stopping travel of 0–0.005 m. The nominal cart completed one full crossing before each goal and yielded instead of finishing the next one. That is a coverage gap against its three-crossing schedule, not a collision. The low cart's zero-contact result depends on the cart's odometry-based right-of-way logic; its body is below the lidar plane.

Development runs retained locally also include the original uncontrolled crossing with 13 contacts, a low-cart baseline with 9 contacts, and a fast validated-memory run that aborted with zero contacts. They motivated the retreat rule and collision-monitor zones. The frozen matrix does not establish safety for uncooperative carts or people, and two seeds are too few for a reliability estimate.
