# MNEMOS completion plan

Run from the repository root on ROS 2 Jazzy. Use a fresh results directory for each study. The startup regression uses the frozen map and goal under `experiments/fixtures/startup/`. For future implementation gates, build the fixtures and checks described in the table alongside the feature. A gate passes when its stated predicates hold. Record failures alongside successes. Simulator timing and path lengths are measurements, not equality checks.

| Step | Work and reproducible check | Required output |
| --- | --- | --- |
| 1. Establish the baseline | Source /opt/ros/jazzy/setup.bash, run `colcon build`, source install/setup.bash, then run `python3 -m unittest discover -s tests -v`. | All nine packages build. Discovery exits 0 with no failures or errors. Record the count. |
| 2. Expire memory evidence | Exercise validation and the adviser's actual callbacks with a fixed clock, a matching avoid episode and known odometry and lidar inputs. Run the focused command below. | A fresh match yields positive bias at most 0.35. An episode older than the configured maximum yields OUTDATED and zero bias. Missing or expired scan **or** odometry yields zero. Fresh inputs restore the positive decision. |
| 3. Reproduce localization startup | Run the blockage trial below in fresh simulation processes for seeds 233, 244 and 245. Inspect the ledger and the final Gazebo pose in each launch log. Diagnose any failure, retain its row and rerun the same seed after the fix. | Each seed initializes AMCL and reaches (1.8, 0.1) within the 45 s action deadline. World endpoint error ≤0.25 m, collision_observed=1 and collision_events=0. Report each seed separately. |
| 4. Integrate spatial advice with Nav2 | Give advice an episode ID, map/session, frame, location and expiry. Consume it in the global costmap. Use a frozen two-corridor grid and identical start/goal for baseline, valid avoid, contradicted, expired and disconnected cases. Capture master-grid cells and the Nav2 global plan for each. | Baseline selects the shorter corridor. Valid avoid raises costs only inside its designated free-space region and selects the alternate corridor. In all three fallback cases the grid and route return to baseline. Every occupied, inflated and unknown cell retains its original value. The command arbiter remains the sole final velocity publisher. |
| 5. Capture and label operator experience | Record joystick or keyboard corrections with their ROS bags. Link episodes to trial, bag, session and outcome. Freeze distinct development and held-out bag lists and thresholds before evaluation. Use the capture, freeze and score commands below. | Every held-out label resolves to a bag interval and episode. Report the intervention classifier's confusion matrix by label, including uncertain cases. No bag occurs in both splits. The report flags measured data and gives denominators for retrieval, contradictory and stale cases. Every contradicted or expired fixture yields zero influence. Report measured errors as well as successes. |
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

### Step 5 operator study

For an unattended rehearsal, source ROS Jazzy and the built workspace, then run `python3 scripts/check_operator_pipeline.py results/local/step5-rehearsal` in a fresh directory. It launches two headless Nav2 trials, deliberately turns in the development trial and waits in the held-out trial, freezes the split, scores the scripted labels twice and requires identical reports. This exercises the ROS bag and scoring workflow with explicitly synthetic inputs.

For the archived lab protocol, add `--environment lab` to both capture commands. For a new warehouse study, use warehouse recordings for both splits. For a measured study, source ROS Jazzy and the built workspace. In the repository root, start each recording in a fresh directory. The default configuration runs Gazebo with the intervention recorder active and the memory adviser disabled. Watch Gazebo and focus the capture terminal to enter corrections. W advances, A and D turn, Space stops, and R releases. Each key holds override for 0.8 seconds. Let Nav2 finish to record its outcome. Use Q to interrupt a run.

```bash
source /opt/ros/jazzy/setup.bash
source install/setup.bash
study=results/local
python3 scripts/capture_operator.py "$study/operator-dev-501" --seed 501
python3 scripts/capture_operator.py "$study/operator-held-502" --seed 502 --scenario novel_obstacle
python3 scripts/operator_study.py freeze "$study/operator-manifest.json" \
  --development "$study/operator-dev-501" --held-out "$study/operator-held-502"
python3 scripts/operator_study.py template "$study/operator-manifest.json" "$study/operator-labels.json"
```

The manifest binds both splits, trial outcomes, session identifiers, bag intervals, input file hashes and scoring thresholds. Keep it with the evidence. The freeze command accepts multiple directories per split. To inspect a single recording before freezing, use `python3 scripts/operator_study.py inspect SESSION OUTPUT.json`. Its observations include the commands, pose and bag-relative time of each correction. The bag and episode database share the host wall clock. Each event UUID must match a stored episode created inside a complete override interval, with at most one second between creation and bag receipt. Interrupted navigation actions with a recorded interruption traceback retain an unknown goal result.

Review the intervals and fill the annotation template before scoring. Set `reviewer` to the reviewer's identifier and `data_kind` to `measured` for operator recordings or `synthetic` for scripted trials. Assign each episode one intent from `avoid`, `prefer`, `wait`, `recovery` and `uncertain`. Use `uncertain` when the recording leaves the intent unclear. For each held-out episode, list relevant earlier same-map development episode IDs in `relevant_development_ids`. In `validation_pairs`, map the reviewed development IDs to `admissible`, `contradicted` or `stale`. An empty list or object records zero matches or judgments. Inspect a bag independently with `ros2 bag info SESSION/bag` and use the template's start offset for replay in an unused ROS domain.

```bash
python3 scripts/operator_study.py score "$study/operator-manifest.json" "$study/operator-labels.json" "$study/operator-report.json"
python3 scripts/operator_study.py score "$study/operator-manifest.json" "$study/operator-labels.json" "$study/operator-repeat.json"
cmp "$study/operator-report.json" "$study/operator-repeat.json"
```

Inspect the confusion matrix, per-episode predictions, retrieval queries, validation denominators and overrides that yielded no episode. A denominator of zero means that category has no measured coverage. The separate controlled checks perturb geometry and age with a matched positive control. Each contradicted and expired check must produce zero bias. Raw bags and drafts belong in `results/local/`.

### Steps 6 and 7

Step 6 uses the warehouse AMR, the packaged warehouse map and a delivery at (3.2, 0.1) m. Run the clear-aisle preflight in a new directory and the blocked-aisle preflight with `capture_operator.py --scripted-check avoid-blockage --environment warehouse`. The freeze command checks both measured navigation outcomes, contact observability and world geometry. It requires a spatially anchored warehouse avoid episode and records the source bag digest and input device. This prior supports an unattended simulation comparison. Step 5's human-label evaluation remains separate.

```bash
python3 scripts/warehouse_study.py freeze "$STUDY" --clear "$CLEAR_RUN" --blocked "$BLOCKED_CAPTURE"
python3 scripts/warehouse_study.py run "$STUDY"
python3 scripts/warehouse_study.py status "$STUDY"
python3 scripts/audit_warehouse_study.py "$STUDY"
python3 scripts/report_ablation.py --database "$STUDY/trials.sqlite3" --minimum-trials 20 \
  --output "$STUDY/report.json"
```

Use a clean checkout of the frozen revision and its built ROS installation when resuming a study. The manifest uses shuffle seed 731 and the same 20 simulator seeds in each cell. Each attempt has its own directory and ledger. A navigation failure remains in the comparison. Only attempts without a trial row get one infrastructure retry. The status command reports remaining trials and collision-observed pairs against A for each configuration and scenario. The audit waits for the active run to finish, verifies the frozen input hashes, and matches each ledger row to one per-attempt database. Its result is saved in `step6-audit.json`. Require 320 verified outcomes and 20 observed pairs in every comparison before publishing a Step 6 result.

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

- Step 5 capture and scoring passed an unattended end-to-end rehearsal in `results/local/step5-automated-1`. Seeds 506 and 507 each reached the goal and produced one linked episode in a separate bag. The held-out scripted stop was classified as avoid, giving one error in one example. Retrieval returned one irrelevant episode. The controlled matched, contradicted and expired cases yielded biases of 0.35, 0 and 0. Repeated scoring produced identical report bytes. The full suite passed all 72 tests.
- The first operator recording, `results/local/operator-dev-501`, contains 15 episodes. All 15 resolve to complete override intervals, with zero unmatched override intervals. The navigation action was interrupted before returning a goal result. The local review packet is `observations.json` in the session directory. The measured Step 5 gate remains open pending a distinct held-out operator recording and reviewed labels.

- The first clear-warehouse preflight (seed 902) completed navigation with collision observation unavailable. A floor contact sensor now reports wheel and caster contact in a clear aisle, and the counter excludes ordinary ground contact. Fresh preflights in the clear aisle (904) and with the movable blockage (905) both reached the delivery goal with collision observation active and zero recorded collisions. Seed 905 produced a scripted avoid episode at approximately (0.63, -0.22) m in the warehouse map. The full suite passed 75 tests.

- Started the warehouse matrix from isolated revision `7450120`. An independent simulated rack-contact check registered wheel, chassis and deck contact pairs, with zero events from floor contact alone. The first frozen trial (D, familiar clear, seed 1002) reached its goal in 14.71 s with collision observation active and zero collision events. Local progress updates after each trial in `results/local/warehouse-step6/progress.json`.

- Step 6 passed on frozen revision `7450120`. All 320 unique configuration/scenario/seed combinations matched their recorded attempts. Each of the 16 cells used all 20 seeds, and each of the 12 comparisons against baseline had 20 collision-observed seed pairs. The seven frozen input hashes matched.
- The warehouse AMR reached 319 goals. Nav2 aborted the retrieval-only run (C, cleared passage, seed 1003). Collision sensing was active for all 320 trials and recorded zero events. Two interrupted attempts produced no outcome and were retried, giving 322 attempts for 320 scored results. The C and D arms used a scripted warehouse prior. [Outcomes in frozen run order](results/warehouse-step6/outcomes.csv) · [Step 6 audit](results/warehouse-step6/audit.json)

## Steps 8-13

> Next-phase plan supplied by the project owner. Steps 1–7 above are preserved unchanged. Execute Steps 8–13 in order. The existing study used scripted memory; baseline A and validated memory D both reached 80/80 goals, and human interpretation accuracy remains unmeasured.

### Working agreement

1. Surgical edits only; read each step's source files before writing. Code wins over this plan where names differ; record discrepancies in `docs/PLAN_DEVIATIONS.md`.
2. Never modify `results/warehouse-step6/`, `results/traffic-study/`, or `experiments/protocols/mnemos_ablation.yaml`. New studies use new protocols/directories. Seeds 1001–1020 remain reserved.
3. Pre-register every new study in YAML: scenarios, configurations, seeds, one primary metric per scenario, and statistical test. Commit and tag before scored trials. Pilots may precede freezing but are never results. Do not tune on held-out data or alter scenarios after scoring.
4. Report nulls and failures honestly. Scope every report to simulation and one or two warehouse maps.
5. Every new module gets unit tests. Each step requires `colcon build --symlink-install --parallel-workers 2`, `source install/setup.bash`, and `python3 -m unittest discover -s tests -v`. Existing tests must keep passing.
6. Every new script takes `--seed` and `--output`, uses a fresh output directory, and records the git revision. Environment: Ubuntu 24.04, ROS 2 Jazzy, Gazebo Harmonic; `--headless` for Gazebo, `SDL_VIDEODRIVER=dummy` for UI tests.
7. After each completed step, zip project files to `outputs/mnemos-step-<N>.zip`, excluding `build/`, `install/`, `log/`, `results/local/`, `.git/`, and `__pycache__/`. Summarize changes, tests, and remaining work.
8. Ask only when blocked. Resolve ambiguity conservatively and document it.

### Step 8: Operator console (lidar first-person view + WASD)

**Purpose:** Replace jerky terminal driving with key-release-aware capture for Step 10.

**Read first:** `scripts/capture_operator.py`, `src/mnemos_control`, `src/mnemos_intervention/mnemos_intervention/recorder.py`, Nav2 velocity parameters, and Step 5 above.

- Add `operator_console.py` and an `operator_console` entry point in `mnemos_intervention`, using pygame.
- Render `/scan` as a forward ±50° view: beam angles map to columns, inverse-range bar heights are bounded, closer bars are brighter, NaN/inf mean open/max range, and neighboring columns get a small median filter. Include a horizon and floor/ceiling gradient.
- Add a 360° radar inset, robot marker, heading tick, linear/angular command, AUTO/HUMAN mode, available goal status, and a red border below configurable 0.35 m proximity. Never show memory advice/state during capture.
- W/S forward/back, A/D turn, combinations form arcs, Shift boosts, Space stops, R releases override. Ramp acceleration defaults: 0.8 m/s² and 2.0 rad/s², configurable. Read caps from Nav2 limits.
- A configurable 300 ms key-event watchdog and focus loss publish zero. Drive keys engage the existing override interface. Preserve arbiter and recorder logic unless a test proves a change necessary; document any change.
- Preserve capture CLI and outputs; add `--ui {lidar_fpv,terminal}`, default `lidar_fpv`, and metadata `ui_mode`/`ui_version`. Optional `--camera` overlays RGB if available; default off.
- Declare pygame dependencies and installation in `CONTRIBUTING.md`.
- Test synthetic empty/wall/gap/inf/NaN scans, capped ramps, watchdog/focus stops, pygame key-up, and a dummy-video scripted ROS capture that produces an episode.
- **Exit:** build/full tests pass, recorded episode with `ui_mode: lidar_fpv`, `docs/OPERATOR_CONSOLE.md`, zip, summary.

### Step 9: Scenarios where baseline can fail, plus richer metrics

**Read first:** original ablation protocol, warehouse fixtures, `src/mnemos_evaluation`, `scripts/run_seeded_trial.py`, `docs/WAREHOUSE_TRAFFIC.md`.

Implement all four seeded candidates as new fixtures and `experiments/protocols/mnemos_hard_scenarios.yaml`: recurring-hazard aisle; movable blockage near the default cost-minimizing path; preferred longer/clearer corridor; narrow aisle with tight clearance. Placement jitter must be deterministic.

Record goal success, time, odometry path length, minimum obstacle clearance, near-miss events below a predeclared threshold (default 0.30 m), replans, recovery triggers, and contact events with contact observability.

Pilot A and D on each candidate using seeds 9001–9005 (never reuse for scoring). Keep only scenarios showing a measurable baseline deficit on at least one metric; document all outcomes and keep/drop decisions in `docs/PILOT_NOTES.md`. For each kept scenario pre-register one primary metric, paired Wilcoxon signed-rank comparison, bootstrap 95% interval of paired differences, and effect size. Commit/tag `step9-protocol-frozen` before running A–D with seeds 2001–2020. Scripted commissioning memory remains allowed and must be identified.

Optional baseline E only afterward: minimal APPLI-style contextual Nav2 parameter selection from the same corrections, clearly labeled as simplified rather than a reproduction; if too large, write `docs/BASELINE_E_DESIGN.md`.

Publish `results/hard-scenarios/` CSV, per-trial records, reconciled audit JSON, report JSON, and paired-difference plots with intervals. **Exit:** at least two kept scenarios where D beats A with the primary-metric interval excluding zero, **or an honest documented finding that it does not**; reconcile every trial, build/tests, zip, summary.

### Step 10: Human corrections and interpretation accuracy

Cannot recruit operators; provide tooling for the owner. **Read first:** Step 5, capture script, intervention and evaluation packages.

- `scripts/run_operator_session.py`: defined scenarios via Step 8 UI, pseudonymous `op01`-style IDs, no personal data. Manifest records ID, order, seeds, UI version, revision, timestamps. Target 3–5 operators × 20–30 corrections across avoid/prefer/wait/recovery.
- Split by operator, hold out at least one whole operator. Freeze `experiments/human_study/split.json` and tag before tuning. Tune only development data; score held-out exactly once at the end.
- `scripts/make_labeling_template.py`: CSV with system interpretation removed, rendered scan/pose and command trace, `label` (five classes) and `notes`. Two independent labelers.
- `scripts/score_labels.py`: Cohen's kappa and reconciled labels; flag disagreements for adjudication, never silently resolve them.
- `scripts/score_interpretation.py`: accuracy, per-class precision/recall/F1, confusion matrix, uncertain rate, accuracy including/excluding abstentions, JSON plus confusion figure. Separate development and held-out results.
- New frozen/tagged protocol and seeds 3001–3020 for C/D on Step 9 scenarios using memory from real operator recordings.
- Test split freezing, absence of labels from blind templates, known confusion matrices, and hand-computed kappa. Run the whole pipeline on explicitly synthetic sessions (`synthetic: true`); never report synthetic inputs as human results.
- **Exit:** tooling/tests and synthetic dry run pass, `docs/HUMAN_STUDY_PROTOCOL.md`, zip, summary. Real human results are supplied later by the owner.

### Step 11: Stress-testing the validation logic

**Read first:** memory adviser, C++ memory layer, `scripts/check_memory_route.py`. Inject at sensor/TF/parameter boundaries without changing production logic.

Perturb pose by 0.1/0.25/0.5 m and 5/15°; mismatch map sessions; drop 10/30/50% of lidar beams; shift obstacles 0.1/0.25/0.5/1.0 m; test age immediately inside/outside expiry. For each level over 20 seeds measure false accept, false reject, abstention, and Step 9 downstream navigation metric. Define applicability ground truth from scenarios, not adviser output.

Sweep radius {0.35,0.55,0.75,1.0} m, three expiry ages, and three geometry thresholds. Plot sensitivity and false accept/reject tables. Recommend defaults only; changing production defaults requires owner approval.

**Exit:** validation precision/recall tables, sensitivity plots, harness tests, `docs/VALIDATION_STRESS.md` with limitations, build/full tests, zip, summary.

### Step 12: Generalization

**Read first:** simulation worlds/maps, warehouse fixtures, memory package.

Add a second warehouse SDF with different rack geometry and aisle widths, matching 5 cm grid, goal and initial-pose fixtures, parallel file layout, and map/environment selection. Repeat Step 9's frozen protocol structure under a new protocol/tag and seeds 4001–4020. Record memories in the new session; test rejection of cross-session advice.

Test conflicting avoid/prefer episodes, 10/50/200/1000 episodes, and long sessions. Measure retrieval p50/p95, conflict correctness, DB growth, and costmap update time; plot scaling. If conflict handling is undefined, document current behavior and propose a minimal rule in `docs/MEMORY_CONFLICTS.md`; implement only after owner approval.

**Exit:** two-map results with matching protocol shape, scaling plot, tests, limitations, zip, summary.

### Step 13: Package, position, and publish

Preserve README structure and honest framing that baseline and validated memory both succeeded in the first study; add Steps 9–12 results only when they exist. Provide owner-pastable GitHub description and topics: `ros2`, `nav2`, `amr`, `learning-from-demonstration`, `episodic-memory`, `warehouse-robotics`, `gazebo`.

Create `CITATION.cff` naming Ashmit Singh (plus owner-listed contributors), repository URL, Apache-2.0, and audited revisions; update README citation accordingly. Tag `v0.2.0` with changelog. GitHub Actions in `ros:jazzy` installs dependencies, builds with colcon, and runs unit tests; exclude Gazebo trials from CI.

Create a 4–6 page technical report in `docs/report/` (LaTeX or Markdown): motivation; related work; recorder/interpreter/retrieval/validation/costmap/arbiter method; available Steps 6/9/10/11/12 results; limitations (simulation, maps, operator count, scripted versus human memory); conclusion.

Verify title, authors, year, identifier before citing: Wang/Xiao/Liu/Warnell/Stone, *APPLI: Adaptive Planner Parameter Learning From Interventions*, ICRA 2021, arXiv:2011.00400; Xiao et al., *APPL: Adaptive Planner Parameter Learning*, arXiv:2105.07620; Peng/Liu/Zhou, *Data-Efficient Learning from Human Interventions for Mobile Robots*, arXiv:2503.04969; *Learning Risk-Aware Costmaps via Inverse Reinforcement Learning for Off-Road Navigation*, arXiv:2302.00134. Omit unverifiable citations and document why.

Learning from human navigation corrections is not new. Position MNEMOS as auditable discrete episodic memory with live validation, expiry, abstention, and intent interpretation layered onto Nav2. Do not claim general novelty for learning from corrections.

If the owner has a differential-drive base, optionally document localization, scan interface, arbiter wiring, and safety changes in `docs/HARDWARE_PORT.md`; do not operate hardware.

**Exit:** clean-checkout CI passes, report renders/builds, citations verified, release notes drafted, zip, summary.

### Definition of done

Steps 8–13 each require passing build/tests and an archive in `outputs/`. Every study needs a frozen tagged protocol and reconciled audit. `docs/PLAN_DEVIATIONS.md` records discrepancies. Frozen earlier artifacts remain unchanged. Every README/report claim has evidence under `results/`.
