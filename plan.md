# MNEMOS completion plan

Run from the repository root on ROS 2 Jazzy. Use a fresh results directory for each study. The startup regression uses the frozen map and goal under `experiments/fixtures/startup/`. For future implementation gates, build the fixtures and checks described in the table alongside the feature. A gate passes when its stated predicates hold. Record failures alongside successes. Simulator timing and path lengths are measurements, not equality checks.

| Step | Work and reproducible check | Required output |
| --- | --- | --- |
| 1. Establish the baseline | Source /opt/ros/jazzy/setup.bash, run `colcon build`, source install/setup.bash, then run `python3 -m unittest discover -s tests -v`. | All nine packages build. Discovery exits 0 with no failures or errors. Record the count. |
| 2. Expire memory evidence | Exercise validation and the adviser's actual callbacks with a fixed clock, a matching avoid episode and known odometry and lidar inputs. Run the focused command below. | A fresh match yields positive bias at most 0.35. An episode older than the configured maximum yields OUTDATED and zero bias. Missing or expired scan **or** odometry yields zero. Fresh inputs restore the positive decision. |
| 3. Reproduce localization startup | Run the blockage trial below in fresh simulation processes for seeds 233, 244 and 245. Inspect the ledger and the final Gazebo pose in each launch log. Diagnose any failure, retain its row and rerun the same seed after the fix. | Each seed initializes AMCL and reaches (1.8, 0.1) within the 45 s action deadline. World endpoint error ≤0.25 m, collision_observed=1 and collision_events=0. Report each seed separately. |
| 4. Integrate spatial advice with Nav2 | Give advice an episode ID, map/session, frame, location and expiry. Consume it in the global costmap. Use a frozen two-corridor grid and identical start/goal for baseline, valid avoid, contradicted, expired and disconnected cases. Capture master-grid cells and the Nav2 global plan for each. | Baseline selects the shorter corridor. Valid avoid raises costs only inside its designated free-space region and selects the alternate corridor. In all three fallback cases the grid and route return to baseline. Every occupied, inflated and unknown cell retains its original value. The command arbiter remains the sole final velocity publisher. |
| 5. Capture and label operator experience | Record joystick or keyboard corrections with their ROS bags. Link episodes to trial, bag, session and outcome. Freeze distinct development and held-out bag lists and thresholds before evaluation. Run the labeled-data command below. | Every held-out label resolves to a bag interval and episode. Report the intervention classifier's confusion matrix by label, including uncertain cases. No bag occurs in both splits. The report flags measured data and gives denominators for retrieval, contradictory and stale cases. Every contradicted or expired fixture yields zero influence. Report measured errors as well as successes. |
| 6. Execute the frozen experiment | Generate the manifest below and run the 4 configurations across 4 scenarios on the same 20 seeds in a recorded randomized order. Save input map, prior episodes, parameters and software revision. Keep all attempts including startup failures. Verify collision observability on clear worlds as well as worlds with a box before collecting data. | 320 unique planned configuration/scenario/seed triples. Match all 320 to recorded outcomes, flag retries separately, and verify all 16 cells have the same 20 distinct seeds. Each comparison has 20 collision-observed pairs. An unobserved count is missing data. |
| 7. Publish reproducible results | Generate the report below twice from the frozen ledger and compare with `cmp`. Publish the protocol, evidence references, failure cases and confidence intervals. | Reports compare byte-for-byte, complete_protocol and memory_metrics_complete are true, and every paired claim has the specified seed coverage. Record collision safety for each comparison, including any failure. An adverse result is reportable. |

## Commands

Steps 2 and 3 use the installed ROS workspace. Step 2 uses a temporary database and fixed episode and receipt clocks. Require two passing tests with no skips. Start each series in its own directory so old logs and trial memory cannot enter the check. The three seed values, the two-second service discovery allowance, and the 0.25 m world-space tolerance are engineering choices for this regression.

```bash
source /opt/ros/jazzy/setup.bash
source install/setup.bash
python3 -m unittest discover -s tests -p 'test_memory_expiry.py' -v
repo=$PWD
mkdir -p "$repo/results/local"
series=$(mktemp -d "$repo/results/local/startup-XXXXXX")
(
  cd "$series" || exit 1
  for seed in 233 244 245; do
    ROS_DOMAIN_ID=$((seed-160)) GZ_PARTITION="${series##*/}_$seed" \
      python3 "$repo/scripts/run_seeded_trial.py" \
      --configuration A_baseline --scenario temporary_blockage --seed "$seed" \
      --map "$repo/experiments/fixtures/startup/lab.yaml" --goal "$repo/experiments/fixtures/startup/goal.json" \
      --database startup.sqlite3 --initial-pose 0 0 0 --goal-timeout 45 --headless || exit 1
  done
)
python3 scripts/check_startup_series.py "$series"
```

For steps 5–7, supply the measured dataset, provenance reference and frozen study ledger produced by the preceding steps.

```bash
python3 scripts/evaluate_memory_dataset.py --input "$LABELS" --data-kind measured \
  --source "$BAG_MANIFEST" --seed 1 --output results/held-out.json
python3 experiments/runners/ablation_runner.py --seeds {1001..1020} \
  --manifest results/study-manifest.csv
python3 scripts/report_ablation.py --database "$STUDY_LEDGER" --minimum-trials 20 \
  --output results/study-report.json
```

## Execution record

Starting revision `e25dff9`. The previous seed 244 blockage run reached the goal in 20.3 s, traveled 2.48 m and recorded zero collisions with observation enabled.

- Step 1 passed at the starting revision. All nine packages built and all 66 existing tests passed.
- Step 2 passed. Before the fix the new regression checks returned VALID for the expired episode and a bias of 0.35 for an expired scan. With the fix, both focused checks and all 68 tests passed. The adviser uses a configurable 2.5 s receipt timeout for odometry and lidar.
- Step 3 initially reproduced the seed 233 startup timeout. Seeds 244 and 245 reached their goals. The seed 233 log shows the smoother could not send its lifecycle transition reply during startup. The Nav2 launch now gives Fast DDS service reply writers two seconds for discovery and honors an explicitly configured profile. This choice follows the timeout handling in [rmw_fastrtps for Jazzy](https://github.com/ros2/rmw_fastrtps/blob/jazzy/rmw_fastrtps_shared_cpp/src/rmw_response.cpp).
- A retry in the original ledger reached the seed 233 goal, then the ledger rejected the duplicate key. Its result is excluded from the acceptance series. The command above now creates a separate ledger and logs for each series.
- In the next series, seeds 233 and 245 passed. Seed 244 timed out waiting for a Gazebo world and produced no world pose. A Gazebo child from the earlier seed 244 launch still occupied the reused partition. The runner now terminates its entire trial process group. The documented command assigns a unique Gazebo partition to each series and seed. A separate process check confirmed cleanup when the launch parent had already exited.
- Step 3 passed in the fresh series `results/local/startup-hNVRrZ`. Each seed ran exactly once against the frozen map and goal. The verifier exited 0.

| Seed | Time to goal (s) | World endpoint error (m) | Observed collisions |
| ---: | ---: | ---: | ---: |
| 233 | 18.93 | 0.158 | 0 |
| 244 | 19.71 | 0.174 | 0 |
| 245 | 21.39 | 0.176 | 0 |

Step 4 implementation and deterministic simulation gate passed. The layer is disabled by default, accepts only validated advice for the configured map session, applies cost to free cells within 0.55 m of the recorded map position, and removes it when advice expires or validation abstains. Steps 5–7 await evidence or implementation. Some ROS processes still log errors on teardown after the measured trial, which remains a follow-up for running the larger study.

- Step 4 passed with `source /opt/ros/jazzy/setup.bash && source install/setup.bash && ROS_DOMAIN_ID=65 python3 scripts/check_memory_route.py --output results/local/step4-d`. The baseline route used the upper corridor. The fixed-clock recorded intervention resolved to map position (0, 0.575) and changed 110 free cells. Valid advice selected the lower corridor. Contradicted geometry, an expired episode, and adviser disconnection each restored the baseline route and complete costmap snapshot. Occupied and unknown cell checks passed. `/cmd_vel` had one publisher, the command arbiter.
