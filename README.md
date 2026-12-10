# MNEMOS

**Memory-Driven Navigation through Experience and Spatial Reasoning**

MNEMOS is a ROS 2 research platform for a simulated warehouse autonomous mobile robot (AMR). **When a person steers around an obstacle, what should the robot remember the next time it visits that aisle?** MNEMOS records the correction, checks it against the next lidar observation, and can use a validated memory to change the route Nav2 plans.

[Current status](#current-project-status) · [Watch the updated AMR in the AWS warehouse](#realistic-warehouse-environment) · [Watch the original warehouse delivery](#warehouse-delivery) · [See memory change a route](#how-memory-changes-a-route) · [Run it locally](#quickstart) · [Inspect the studies](#evidence-and-remaining-limits) · [Data flows](#detailed-data-flow) · [Decisions](#how-decisions-are-made)

## Current project status

MNEMOS is a **simulation research platform**, not a validated physical warehouse robot. As of 10 December 2026, the implementation and evaluation stand here:

| Work | Current state | Evidence or next gate |
| --- | --- | --- |
| Core AMR, localization, Nav2, intervention memory, and command arbitration | Implemented | [Architecture](#architecture), [controlled memory-route check](#how-memory-changes-a-route), and [320-trial warehouse study](#warehouse-study) |
| Lidar operator console (Step 8) | Implemented; synthetic UI-to-recorder smoke check passed | [Controls and limits](docs/OPERATOR_CONSOLE.md), [smoke record](results/step8-console/smoke.json) |
| Hard-scenario pilot (Step 9) | Complete: 40/40 trial outcomes audited; three scenarios retained | [Pilot decisions](docs/PILOT_NOTES.md), [pilot audit](results/hard-scenarios-pilot/audit.json), [frozen protocol](experiments/protocols/mnemos_hard_scenarios.yaml) |
| Hard-scenario scored comparison (Step 9) | **Running:** 240 planned A–D trials on seeds 2001–2020; no scored finding yet | Protocol frozen at [`step9-protocol-frozen`](https://github.com/ashmitsingh7/MNEMOS/tree/step9-protocol-frozen); report and reconciled results will follow |
| Human-labeled interpretation study, validation stress tests, two-map generalization, and release packaging (Steps 10–13) | Remaining | [Execution plan](plan.md#steps-8-13) |

The AWS warehouse port is a separate engineering demonstration. It does not yet satisfy the two-map generalization study. The current full build completes 10 ROS packages, and the unit suite passes **102 tests**. Human-labeled interpretation accuracy remains unmeasured.

## Warehouse delivery

[![Animated excerpt from the recorded mission. An overhead camera shows the yellow AMR turning around a box while a synchronized onboard camera shows the view from its nose.](docs/media/warehouse-preview.gif)](docs/media/warehouse-delivery.mp4?raw=true)

**[Play or download the narrated walkthrough · 2 min 45 s · MP4](docs/media/warehouse-delivery.mp4?raw=true)**

Follow one continuous Gazebo mission, recorded with three warehouse cameras and the onboard RGB camera. The replay synchronizes the footage with the global plan, estimated robot position, wheel odometry, and the memory adviser's actual decisions. The amber trail follows the robot's estimated position. The teal line shows where Nav2 plans to go.

| Chapter time | What to look for |
| --- | --- |
| 0:14 · Mission plan | Three goals on the warehouse map, starting at the aisle entrance. |
| 0:44 · Memory inspection | A previously recorded avoidance episode changes from *valid* to *tentative* as the robot moves. |
| 1:01 · Passing the obstruction | The AMR bends south of the box and returns to the first delivery waypoint. |
| 1:28 · Receiving | The robot rounds the end of a pallet rack and turns north toward the dock. |
| 1:57 · North aisle | The carrier turns west for the longest leg. |
| 2:26 · Debrief | All three goal outcomes, per-leg distances, and final position error. |

The AMR reached **3 of 3 goals**, traveled **11.72 m** by wheel odometry, and finished **0.19 m** from the final requested position in Gazebo's world frame. Contact sensing was active on all three legs. The run recorded zero collision events and zero human overrides. It used a scripted warehouse memory and seed `1118`. The study below used its own frozen set of single-goal trials.

## How memory changes a route

[![Two recorded Nav2 costmaps with the same start and goal. The baseline path passes above the wall. A validated avoid episode raises traversal cost in the upper corridor, and the new path goes below the wall.](docs/media/memory-route-preview.jpg)](docs/media/memory-route-comparison.mp4?raw=true)

**[Watch the five-state planner replay · 21 s · MP4](docs/media/memory-route-comparison.mp4?raw=true)**

This controlled test makes the effect of one correction visible. NavFn receives the same start, goal, and 88 × 42-cell map in five conditions. The video traces the **recorded global plans**. Amber cells mark changes from the baseline costmap.

| Condition | Effect on the costmap and plan |
| --- | --- |
| Baseline | The planner selects the shorter upper corridor. |
| Valid avoid episode | The memory layer raises traversal cost in 110 free cells near the correction. The planner selects the lower corridor. |
| Contradicted geometry | The current scan conflicts with the memory. The original grid and upper route return. |
| Expired episode | The age check withdraws the advice. The grid and route match baseline. |
| Disconnected adviser | The last cost patch expires when updates stop. The grid and route match baseline. |

To switch between snapshots yourself, serve the interactive explorer from the repository root, then open **http://localhost:8765**.

```bash
python3 -m http.server 8765 --bind 127.0.0.1 --directory docs/architecture
```

## Architecture

```mermaid
flowchart LR
    Sensors["Lidar and wheel odometry"] --> Localize["AMCL localization"]
    Localize --> Nav["Nav2 planner and controller"]
    Nav --> Arbiter["Command arbiter"]
    Sensors --> Console["Lidar operator console"]
    Operator["Human drive keys"] --> Console
    Console --> Arbiter
    Arbiter --> Wheels["AMR drive"]
    Console --> Recorder["Intervention recorder"]
    Nav --> Recorder
    Sensors --> Recorder
    Recorder --> Store[("SQLite episodes")]
    Store --> Adviser["Recall and validation"]
    Sensors --> Adviser
    Adviser --> Layer["Nav2 memory costmap layer"]
    Layer --> Nav
```

1. **Localize and navigate.** The 0.54 × 0.42 m differential-drive carrier operates in a 14 × 10 m warehouse. Its packaged 5 cm occupancy grid contains walls, racks, and the receiving dock. AMCL localizes against this grid. Live lidar detects movable freight. A separate mapping workflow uses RTAB-Map to build a new grid.
2. **Capture a correction.** During an explicit override, the recorder compares human and autonomous velocity commands. A sustained disagreement can produce an episode containing pose, scan signature, map session, command deltas, interpretation, and confidence. Available interpretations are *avoid*, *prefer*, *wait*, *recovery*, and *uncertain*.
3. **Recall and validate.** The adviser searches recent episodes from the same map session and compares geometry, semantic context, and age with the current observation. It publishes the decision and explanation on `/mnemos/memory_advice`. Missing or stale live inputs cause it to abstain.
4. **Apply the decision.** The enabled costmap layer accepts valid, positive, unexpired advice in the matching frame and session. It can raise the cost of free cells within 0.55 m of the recorded location. Occupied, inflated, and unknown cells retain their original costs. The command arbiter selects between autonomy and an explicit override and owns the final `/cmd_vel` topic.

[Architecture notes](docs/COGNITIVE_ARCHITECTURE.md) · [Intervention recorder](src/mnemos_intervention/mnemos_intervention/recorder.py) · [Memory adviser](src/mnemos_reasoning/mnemos_reasoning/memory_advisor.py) · [Costmap plugin](src/mnemos_costmap/src/memory_layer.cpp)

## Problem statement and research scope

Warehouse layouts change as carts, people, and freight move through aisles. A correction that helped a robot yesterday can become misleading when that aisle clears. MNEMOS investigates how an AMR can retain useful human navigation corrections while withdrawing advice when current observations no longer support it.

The research question is: **can spatially anchored, validated episodic memory improve navigation decisions without reusing contradictory or outdated experience?** The implemented pipeline captures explicit overrides, interprets them, stores episodes, retrieves relevant candidates, validates current context, and emits bounded spatial advice. Navigation remains executable when the adviser abstains.

The completed evidence covers simulation, deterministic memory checks, a 320-trial warehouse ablation, a separate 24-trial coordinated-traffic matrix, an operator-console integration check, and an audited 40-trial hard-scenario **pilot**. The new 240-trial comparison is running and has no scored result yet. Human-labeled held-out correction accuracy remains unmeasured. These results do not establish physical robot reliability or a general improvement over baseline: baseline and validated memory both reached 80/80 goals in the frozen warehouse study.

## AMR components and their roles

| Component | Implemented role | Contribution to MNEMOS |
| --- | --- | --- |
| Differential-drive carrier | 0.54 × 0.42 m chassis, two drive wheels, payload deck | Provides a warehouse delivery platform and repeatable motion |
| Wheel odometry | Reports motion and supports the odom frame | Supplies navigation context and measured path length |
| 2D lidar | 720 samples, 10 Hz, up to 8 m; sensor height 0.25 m | Supports AMCL, obstacle costmaps, and memory scan comparison |
| RGB-D camera | 640 × 480 images and depth at 15 Hz | Supports the separate mapping workflow and recorded observation; it is not the active collision-monitor input |
| IMU | Simulated sensor and ROS bridge | Makes inertial measurements available; the trials do not establish an IMU fusion benefit |
| Saved occupancy map and AMCL | Localize the robot against the warehouse grid | Put goals, observations, and remembered locations into spatial context |
| NavFn and Regulated Pure Pursuit | Global route planning and route following | Convert a goal and costmap into autonomous motion |
| Collision monitor | Stop, slowdown, and footprint approach checks | Constrains autonomous commands using live lidar |
| Command arbiter | Selects autonomy or explicit human override; stops on stale input | Owns the final velocity command and preserves intervention provenance |
| Lidar operator console | Key-state WASD driving, forward scan view, radar inset, watchdog stop | Captures cleaner explicit corrections through the existing arbiter and recorder interface |
| Intervention recorder and interpreter | Compare operator and autonomous intent and label episodes | Turn corrections into stored experience |
| SQLite episode store and adviser | Retrieve and validate contextual memories | Decide whether previous experience remains applicable |
| C++ memory costmap layer | Applies bounded, expiring costs around a remembered location | Lets accepted experience influence route selection |
| Environment contact sensors and trial ledger | Record contact observability, collisions, goals, and travel | Provide evidence for evaluation; these are simulated environment sensors, not a physical bumper |

[Robot sensor model](src/mnemos_simulation/worlds/mnemos_robot.sdf) · [Robot frames](src/mnemos_robot_description/urdf/mnemos.urdf) · [Nav2 parameters](src/mnemos_bringup/config/nav2_params.yaml)

## Detailed data flow

```mermaid
flowchart TB
    World[Gazebo warehouse] --> Scan[Lidar scan]
    World --> Odom[Wheel odometry]
    Map[Saved occupancy map] --> AMCL[AMCL pose estimate]
    Scan --> AMCL
    Odom --> AMCL
    AMCL --> TF[Map to odom to robot transforms]
    Scan --> Costs[Live obstacle costmaps]
    Map --> Costs
    TF --> Costs
    Goal[Delivery goal] --> Planner[NavFn global planner]
    Costs --> Planner
    Planner --> Follow[Regulated Pure Pursuit]
    Follow --> Smooth[Velocity smoother]
    Smooth --> Monitor[Collision monitor]
    Scan --> Monitor
    Monitor --> Auto[Autonomous velocity]
    Auto --> Arbiter[Command arbiter]
    Human[Operator console or terminal velocity and override flag] --> Arbiter
    Arbiter --> Drive[Final cmd_vel and wheel motion]
    Drive --> World
    Human --> Record[Intervention recorder]
    Auto --> Record
    Scan --> Record
    Odom --> Record
    TF --> Record
    Record --> DB[(Episode database)]
    DB --> Recall[Context retrieval]
    Odom --> Recall
    Scan --> Validate[Memory validation]
    Recall --> Validate
    Validate --> Advice[Advice with location and expiry]
    Advice --> Layer[Memory costmap layer]
    Layer --> Costs
    World --> Contacts[Contact observations]
    Contacts --> Ledger[(Trial ledger)]
    Odom --> Ledger
    Goal --> Outcome[Navigation action result]
    Outcome --> Ledger
```

| Interface or artifact | Producer → consumer | Data and purpose |
| --- | --- | --- |
| `/scan` | Gazebo bridge → AMCL, costmaps, recorder, adviser, collision monitor | Lidar observations for localization, geometry comparison, and obstacle response |
| `/odom` | Drive simulation → navigation, recorder, adviser, evaluation | Robot motion, contextual position, and traveled distance |
| `/map` and TF | Map server and localization → navigation and spatial consumers | Occupancy geometry and coordinate transformations |
| `/cmd_vel_autonomy` | Collision monitor → arbiter and recorder | Autonomous command after the monitor's checks |
| `/cmd_vel_human`, `/mnemos/human_override` | Operator interface → arbiter and recorder | Explicit human intent and override state |
| `/cmd_vel` | Command arbiter → Gazebo drive | Final bounded velocity command |
| `/mnemos/command_arbitration` | Arbiter → evaluation and observers | Selected source and reason |
| `/mnemos/memory_advice` | Adviser → memory layer and observers | Validation result, explanation, spatial identity, and bounded influence |
| `/mnemos/contact` | Environment contact sensors → trial runner | Contact observations; robot/environment pairs are counted separately from ground contacts |
| Episode SQLite and ROS bags | Recorder and capture workflow → retrieval and scoring | Durable episodes linked to intervention intervals and source evidence |
| Trial SQLite and traffic JSONL | Goal runner and traffic controller → study report | Goal outcomes, contact counts, cart motion, clearance samples, and yield decisions |

## How decisions are made

### Memory acceptance and withdrawal

```mermaid
flowchart TD
    Tick[Adviser update] --> Fresh{Fresh odometry and lidar?}
    Fresh -->|No| Abstain[Abstain and emit zero influence]
    Fresh -->|Yes| Retrieve[Retrieve contextual episodes from the same map session]
    Retrieve --> Candidate{Applicable candidate available?}
    Candidate -->|No| Abstain
    Candidate -->|Yes| Validate[Check age and current contextual evidence]
    Validate --> Eligible{Valid positive advice?}
    Eligible -->|No| Abstain
    Eligible -->|Yes| Spatial{Usable location, frame, session, and expiry?}
    Spatial -->|No| Clear[Reject or remove memory patch]
    Spatial -->|Yes| Bound[Apply bounded cost to designated free cells]
    Bound --> Replan[Nav2 plans using the resulting costmap]
    Abstain --> Clear
    Loss[Advice expires or adviser disconnects] --> Clear
    Clear --> Base[Restore baseline memory contribution]
```

The live adviser defaults to a 2.5 s input freshness limit. The memory layer preserves occupied, inflated, and unknown cells, and the controlled route test checks that contradicted, expired, and disconnected cases restore the baseline grid and route. Advice is an expiring spatial cost contribution; it does not directly command the wheels.

### Velocity ownership

```mermaid
flowchart TD
    Update[Arbiter update] --> Override{Explicit override active?}
    Override -->|Yes| HumanFresh{Fresh human command?}
    HumanFresh -->|Yes| Human[Select human command]
    HumanFresh -->|No| Stop[Publish zero velocity]
    Override -->|No| AutoFresh{Fresh autonomous command?}
    AutoFresh -->|Yes| Auto[Select autonomous command]
    AutoFresh -->|No| Stop
    Human --> Clamp[Clamp linear and angular speed]
    Auto --> Clamp
    Clamp --> Output[Publish final cmd_vel]
    Stop --> Output
```

The arbiter defaults to a 0.35 s command timeout, 0.45 m/s linear limit, and 1.50 rad/s angular limit. The collision monitor sits on the autonomous command branch. Human override enters the arbiter separately, so the current wiring must not be interpreted as collision-monitor protection of every human command. See [arbitration policy](src/mnemos_control/mnemos_control/policy.py).

### Coordinated traffic decisions

```mermaid
flowchart TD
    Motion[First autonomous motion] --> Schedule[Advance cart schedule on simulation time]
    Schedule --> Fresh{Fresh robot odometry?}
    Fresh -->|No| Pause[Pause cart motion]
    Fresh -->|Yes| Edge{Cart leaving aisle edge?}
    Edge -->|Yes| Priority{Robot reaches conflict zone first?}
    Priority -->|Yes| Yield[Wait at edge]
    Priority -->|No| Clearance[Check next cart movement clearance]
    Edge -->|No| Clearance
    Clearance --> Safe{Movement clears robot?}
    Safe -->|Yes| Move[Move cart and record pose]
    Safe -->|No| Retreat[Retreat toward side away from robot when clear]
    Retreat --> Yield
    Move --> Schedule
    Yield --> Schedule
    Pause --> Schedule
```

This controller uses robot odometry to coordinate the cart. It is an environmental traffic policy, and the low-cart result depends on that coordination. The robot's lidar alone cannot detect a cart below its scan plane. [Traffic implementation and evidence](docs/WAREHOUSE_TRAFFIC.md)

## Recorded snapshots

These are frames extracted from the existing warehouse delivery video. They show the filmed delivery, not the later traffic stress matrix.

| Mission overview · 0:14 | Passing the obstruction · 1:01 | Receiving approach · 1:28 |
| --- | --- | --- |
| ![Mission overview from recorded delivery](docs/media/warehouse-overview.jpg) | ![AMR passing the obstruction](docs/media/warehouse-obstacle.jpg) | ![Receiving approach from recorded delivery](docs/media/warehouse-receiving.jpg) |

The [delivery video](docs/media/warehouse-delivery.mp4?raw=true), [planner comparison video](docs/media/memory-route-comparison.mp4?raw=true), and [interactive architecture explorer](docs/architecture/index.html) complement the flowcharts. Serve the explorer locally using the command above; GitHub displays its source rather than running the HTML page.

## Evidence and remaining limits

| Evidence | Measured result | What it establishes |
| --- | --- | --- |
| Filmed delivery | 3/3 goals, 11.72 m odometry travel, zero observed contacts | One successful multi-goal mission |
| Controlled route fixture | Valid memory changes route; stale, contradicted, or disconnected advice restores baseline | Isolated effect and withdrawal of the memory cost contribution |
| Frozen warehouse ablation | 319/320 goals; contact sensing active throughout; zero contacts | Outcomes across four configurations and four static scenarios |
| Paired traffic matrix | 24/24 goals; zero contacts; minimum sampled center distance 0.813 m | Tested coordinated traffic outcomes across six profiles and two seeds |
| Repeated-traffic coverage | 12/16 runs completed at least two full crossings | Four nominal runs completed only one before the goal; coverage remains explicitly incomplete |
| Operator-console smoke check | One synthetic key sequence produced a recorded episode; its navigation goal timed out | UI-to-recorder integration, not human interpretation accuracy or navigation success |
| Hard-scenario pilot | 40/40 outcomes audited; three candidates retained and one dropped | Scenario selection only; **not** a scored estimate of memory benefit |
| Current automated suite | 10 ROS packages build; 102 unit tests pass | Software regression evidence, separate from live trial results |

The traffic matrix contains 12 baseline/validated-memory pairs. It is too small to estimate deployment reliability, and its success does not establish safe handling of uncooperative carts or people. The hard-scenario pilot exposed shared failures in the narrow aisle; D did not solve them in the pilot. Its blockage candidate passed the gate on wall-clock duration, which is sensitive to simulator load. The scored comparison is still in progress. Human-labeled intervention accuracy, real hardware integration, and broader sensing coverage remain future work. Configured docking parameters do not constitute a validated autonomous charging workflow.

For audit and reproduction, use the [warehouse outcomes](results/warehouse-step6/outcomes.csv), [warehouse audit](results/warehouse-step6/audit.json), [traffic protocol](results/traffic-study/protocol.json), [traffic report](results/traffic-study/report.json), [hard-scenario pilot CSV](results/hard-scenarios-pilot/pilot_outcomes.csv), and [pilot audit](results/hard-scenarios-pilot/audit.json). Individual traffic ledgers and traces are under `results/traffic-study/attempts/`. The hard-scenario scored report will be published only after its full trial audit reconciles.

```bash
# Regenerate the published traffic report from its raw ledgers and traces.
python3 scripts/traffic_study.py report results/traffic-study

# Freeze a fresh study using the published prior, then execute it.
python3 scripts/traffic_study.py freeze results/local/new-traffic-study \
  --seeds 4202 4203 --prior results/traffic-study/inputs/prior.sqlite3
python3 scripts/traffic_study.py run results/local/new-traffic-study --domain 96
```

## Realistic warehouse environment

MNEMOS also runs in a locally bundled [AWS Small Warehouse port for Gazebo Harmonic](docs/REALISTIC_WAREHOUSE.md), with textured racks, cartons, floor markings, bins, and a pallet jack. The original benchmark warehouse remains available.

[![The updated MNEMOS carrier in the AWS warehouse](docs/media/aws-warehouse-carrier.jpg)](docs/media/aws-warehouse-demo.mp4?raw=true)

![Onboard camera in the AWS warehouse](docs/media/aws-warehouse-onboard.jpg)

**[Watch the narrated AWS warehouse mission · 1 min 45 s · MP4](docs/media/aws-warehouse-demo.mp4?raw=true)** — three successful waypoints with the updated compact carrier, synchronized cameras, live route and adviser readout. The adviser abstains because this new map session has no matching episode. [Video details, captions, and measured outcomes](docs/AWS_WAREHOUSE_DEMO.md) · [Carrier design](docs/AMR_MODEL.md).

Use `--environment aws_warehouse` with the capture or trial runner. The new map uses the separate `aws-warehouse-v1` session. An engineering smoke run reached its goal in **25.43 s**, traveling **3.98 m**, with zero observed contacts. [Launch instructions, provenance, and limitations](docs/REALISTIC_WAREHOUSE.md) · [Measured outcome](results/aws-warehouse-smoke/report.json)

## Quickstart

### Build and test

The tested environment is **Ubuntu 24.04, ROS 2 Jazzy, and Gazebo Harmonic**. Start with Jazzy, `colcon`, and an initialized `rosdep` installation. The workspace includes Python ROS packages and a C++ Nav2 plugin.

```bash
git clone https://github.com/ashmitsingh7/MNEMOS.git
cd MNEMOS
source /opt/ros/jazzy/setup.bash

rosdep update
rosdep install --from-paths src --ignore-src --rosdistro jazzy --skip-keys ament_python -y
colcon build --symlink-install --parallel-workers 2
source install/setup.bash

python3 -m unittest discover -s tests -v
```

The current local build finishes **10 packages**, and the full suite passes **102 tests**. The dependency command skips the `ament_python` build-type key, which rosdep could not resolve on the reference host. Run the following examples from the repository root with both setup files sourced.

### Drive through a blocked aisle

This example starts Gazebo, loads the warehouse map, initializes AMCL at the aisle entrance, and sends a goal at **(3.2, 0.1) m**. A movable box sits halfway to the goal. Each invocation uses a fresh output directory so you can repeat the seed and keep both attempts.

```bash
repo="$PWD"
mkdir -p results/local
trial_dir=$(mktemp -d "$repo/results/local/delivery-XXXXXX")
(
  cd "$trial_dir" || exit 1
  python3 "$repo/scripts/run_seeded_trial.py" \
    --environment warehouse --configuration A_baseline \
    --scenario temporary_blockage --seed 906 \
    --map "$repo/src/mnemos_simulation/maps/warehouse.yaml" \
    --goal "$repo/experiments/fixtures/warehouse/goal.json" \
    --initial-pose 0 0 0
)
```

The default opens Gazebo. Add `--headless` to the runner command for unattended execution. Read the printed `success` field for the action result and `collision_observed` before interpreting `collision_events`. The SQLite ledger is at `$trial_dir/results/trials.sqlite3`, with launch logs under `$trial_dir/results/runtime_logs/`.

### Reproduce the planner comparison

```bash
python3 scripts/check_memory_route.py --output results/local/route-check
```

Inspect `baseline.json`, `valid.json`, `contradicted.json`, `expired.json`, and `disconnected.json` in the output directory. Each contains the cost grid and the Nav2 path. The check also verifies that the command arbiter is the sole publisher of the final velocity command.

### Test changing warehouse traffic

Run the additional [traffic scenarios and paired study](docs/WAREHOUSE_TRAFFIC.md) to test repeated cart crossings, crossing speed and timing, aisle reopening, and a low-visibility cart. Each run records cart positions, yield decisions, clearance samples, navigation outcomes, and contact observations.

The frozen two-seed traffic matrix reached **24 of 24 goals with zero recorded contacts**. Dense, fast, and low-cart profiles completed at least two crossings in all paired runs; the nominal profile completed one before each goal and is flagged for incomplete crossing coverage. The [report and per-trial evidence](results/traffic-study/report.json) retain those distinctions.

### Record an operator correction

```bash
python3 scripts/capture_operator.py results/local/operator-session-01 \
  --environment warehouse --scenario temporary_blockage --seed 501 \
  --ui lidar_fpv
```

Choose a fresh session directory. The default pygame console shows a forward lidar view, 360° radar inset, command HUD, and proximity warning without displaying memory advice. Hold **W/S** to drive forward/back, **A/D** to turn, **Shift** to boost, **Space** to stop, or **R** to release the override. Releasing a drive key stops that command; focus loss or a 300 ms gap in key events also stops motion. Use `--ui terminal` for the earlier terminal workflow. The session retains a ROS bag, episode database, trial ledger, and UI metadata. The executed scripted check produced one episode, but real human-labeled correction accuracy has not been measured. [Console guide](docs/OPERATOR_CONSOLE.md) · [Operator study plan](plan.md#step-5-operator-study)

## Warehouse study

Four configurations ran across a familiar clear route, a temporary blockage, a cleared passage, and a novel obstacle. Each of the 16 configuration/scenario combinations used the same 20 simulator seeds (`1001–1020`). The execution order, warehouse map, goal, parameters, and prior memory were frozen before scoring. Configurations C and D used an avoidance episode from a scripted commissioning run.

| Configuration | Enabled behavior | Goals reached | Recorded collisions |
| --- | --- | ---: | ---: |
| A · Baseline | Conventional Nav2 navigation | 80 / 80 | 0 |
| B · Interpretation | A plus intervention recording and interpretation | 80 / 80 | 0 |
| C · Episodic memory | B plus retrieval of prior episodes | 79 / 80 | 0 |
| D · Validated memory | C plus validation and the global costmap memory layer | 80 / 80 | 0 |
| **Total** | | **319 / 320** | **0** |

**The only aborted goal was C, cleared passage, seed 1003.** The audit reconciled all 320 scored outcomes to individual trial records. Two interrupted attempts were retried, giving 322 attempts in total. Collision sensing was active in all 320 scored trials, and all 12 comparisons with baseline had 20 collision-observed seed pairs.

Baseline and validated memory both reached every goal in this study. The two-corridor test above isolates the route change caused by validated advice. Accuracy on human-labeled, held-out warehouse corrections remains unmeasured. [Per-trial outcomes](results/warehouse-step6/outcomes.csv) · [Final audit](results/warehouse-step6/audit.json) · [Experiment protocol](experiments/protocols/mnemos_ablation.yaml) · [Reproduction workflow](plan.md#steps-6-and-7)

## Hard-scenario study: pilot complete, scored run active

The first warehouse ablation could not detect a goal-success gain between A and D because each reached 80/80 goals. Step 9 adds deterministic freight placements, body-clearance and near-miss measurements, replan counts, recovery triggers, and contact observability. Its revised pilot used five paired seeds (`9011–9015`) for A and D across four candidate scenarios. All **40/40** pilot outcomes reconcile to the trial ledger. The earlier pilot design (`9001–9005`) was stopped after 15 runs shared a near-start deadlock; those incomplete runs are not used for scoring.

| Candidate | Pilot A goals | Pilot D goals | Gate decision |
| --- | ---: | ---: | --- |
| Recurring hazard aisle | 5/5 | 5/5 | Dropped: no qualifying baseline deficit |
| Cost-path blockage | 5/5 | 5/5 | Kept: D was faster on 3/5 pairs by a median 5.83 s of **wall time** |
| Preferred longer corridor | 1/5 | 2/5 | Kept: four baseline failures |
| Narrow aisle | 0/5 | 0/5 | Kept: five baseline failures, with the same failures in D |

The pilot is a **selection exercise, not evidence of a scored memory benefit**. The blockage duration difference may reflect simulator load; path lengths were similar. The narrow-aisle scene may produce a null result because both arms failed every pilot seed. The corridor preference is expressed indirectly by an `avoid` episode; direct `prefer` advice does not lower Nav2 cost in the current layer. [Pilot notes and limitations](docs/PILOT_NOTES.md) · [Per-trial pilot CSV](results/hard-scenarios-pilot/pilot_outcomes.csv) · [Pilot audit](results/hard-scenarios-pilot/audit.json)

The [Step 9 protocol](experiments/protocols/mnemos_hard_scenarios.yaml) was committed and tagged as [`step9-protocol-frozen`](https://github.com/ashmitsingh7/MNEMOS/tree/step9-protocol-frozen) **before** scored seeds `2001–2020` were used. It predeclares one primary metric per kept scenario: wall-clock duration for blockage and goal success for the other two. The planned analysis uses paired Wilcoxon signed-rank tests, bootstrap 95% confidence intervals, and effect sizes. A–D form a **240-trial** matrix. That matrix is running; no scored outcome or significance claim is available yet. Its report, per-trial records, paired-difference plot, and reconciled audit will be published under `results/hard-scenarios/` when complete.

## Remaining research work

1. Finish and audit the frozen Step 9 scored matrix, publish every outcome, and report a benefit, null result, or failure exactly as observed.
2. Add the Step 10 operator-session, blind-labeling, split, and interpretation-scoring tools. Real operator sessions and held-out human accuracy are still outstanding.
3. Run Step 11 validation perturbations for localization drift, stale map sessions, lidar dropout, shifted obstacles, and expiry; measure false accepts and false rejects.
4. Complete Step 12 generalization with a second map session and memory recorded in that session. The AWS warehouse demo is an environment integration check, not this study.
5. Package Step 13 CI, a technical report, verified citations, release notes, and a versioned release. [Detailed acceptance criteria](plan.md#steps-8-13)

## Repository guide

| Start here | Contents |
| --- | --- |
| [Robot description](src/mnemos_robot_description) and [simulation assets](src/mnemos_simulation) | URDF, Gazebo models, warehouse world, and matching localization map |
| [Bringup](src/mnemos_bringup) and [control](src/mnemos_control) | Launch composition, ROS–Gazebo bridges, Nav2 configuration, and command arbitration |
| [Intervention](src/mnemos_intervention), [memory](src/mnemos_memory), and [reasoning](src/mnemos_reasoning) | Episode capture, SQLite storage, retrieval, validation, and advice |
| [Costmap layer](src/mnemos_costmap) | C++ Nav2 plugin that applies validated spatial preferences |
| [Evaluation](src/mnemos_evaluation), [experiments](experiments), and [scripts](scripts) | Trial ledger, fixtures, randomized study runner, and evidence checks |
| [Operator console](docs/OPERATOR_CONSOLE.md) and [hard-scenario pilot](docs/PILOT_NOTES.md) | Current capture workflow, pilot decisions, frozen Step 9 inputs, and limitations |
| [Completion plan](plan.md) and [milestone record](MILESTONE_SUMMARY.md) | Acceptance criteria, executed runs, and remaining evidence |

## Contributing and citation

See the [contribution guide](CONTRIBUTING.md) for development instructions. Credit **Ashmit Singh** when citing MNEMOS and include the repository URL, protocol, and revision used. The audited warehouse study used [revision 7450120](https://github.com/ashmitsingh7/MNEMOS/tree/7450120187b1441aa4caf7c30b76605644addeb3); the hard-scenario protocol was frozen at [revision 2f63455](https://github.com/ashmitsingh7/MNEMOS/tree/2f63455). A formal citation file and technical report are planned for Step 13. The project is distributed under the [Apache License 2.0](LICENSE).
