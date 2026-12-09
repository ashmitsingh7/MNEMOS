# MNEMOS

**Memory-Driven Navigation through Experience and Spatial Reasoning**

MNEMOS is a ROS 2 research platform for a simulated warehouse autonomous mobile robot (AMR). **When a person steers around an obstacle, what should the robot remember the next time it visits that aisle?** MNEMOS records the correction, checks it against the next lidar observation, and can use a validated memory to change the route Nav2 plans.

[Watch the updated AMR in the AWS warehouse](#realistic-warehouse-environment) · [Watch the original warehouse delivery](#warehouse-delivery) · [See memory change a route](#how-memory-changes-a-route) · [Run it locally](#quickstart) · [Inspect the 320-trial study](#warehouse-study) · [Problem statement](#problem-statement-and-research-scope) · [Data flows](#detailed-data-flow) · [Decisions](#how-decisions-are-made) · [Snapshots](#recorded-snapshots)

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
    Human["Operator override"] --> Arbiter
    Arbiter --> Wheels["AMR drive"]
    Human --> Recorder["Intervention recorder"]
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

The current evidence covers simulation, deterministic memory checks, a 320-trial warehouse ablation, and a separate 24-trial coordinated-traffic matrix. Human-labeled held-out correction accuracy remains unmeasured. These results do not establish physical robot reliability or a general improvement over baseline: baseline and validated memory both reached 80/80 goals in the frozen warehouse study.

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
    Human[Operator velocity and override flag] --> Arbiter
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
| Current automated suite | 78 tests passed at the traffic implementation milestone | Software regression evidence, separate from live trial results |

The traffic matrix contains 12 baseline/validated-memory pairs. It is too small to estimate deployment reliability, and its success does not establish safe handling of uncooperative carts or people. Human-labeled intervention accuracy, real hardware integration, and broader sensing coverage remain future work. Configured docking parameters do not constitute a validated autonomous charging workflow.

For audit and reproduction, use the [warehouse outcomes](results/warehouse-step6/outcomes.csv), [warehouse audit](results/warehouse-step6/audit.json), [traffic protocol](results/traffic-study/protocol.json), [traffic report](results/traffic-study/report.json), and individual trial ledgers and traces under `results/traffic-study/attempts/`.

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
colcon build --base-paths src --symlink-install --parallel-workers 2
source install/setup.bash

python3 -m unittest discover -s tests -v
```

A verified clean-checkout build finished **10 packages** and passed **75 tests**. The dependency command skips the `ament_python` build-type key, which rosdep could not resolve on the reference host. Run the following examples from the repository root with both setup files sourced.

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
  --environment warehouse --scenario temporary_blockage --seed 501
```

Choose a fresh session directory. Watch Gazebo and use the capture terminal for keyboard input. Press **W** to advance, **A/D** to turn, **Space** to stop, or **R** to release the override. Let Nav2 finish to save the goal outcome. The session includes a ROS bag, episode database, and trial ledger. The study workflow explains how to freeze separate development and held-out recordings, prepare a blind labeling template, and score the reviewed episodes. [Operator study workflow](plan.md#step-5-operator-study)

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

## Repository guide

| Start here | Contents |
| --- | --- |
| [Robot description](src/mnemos_robot_description) and [simulation assets](src/mnemos_simulation) | URDF, Gazebo models, warehouse world, and matching localization map |
| [Bringup](src/mnemos_bringup) and [control](src/mnemos_control) | Launch composition, ROS–Gazebo bridges, Nav2 configuration, and command arbitration |
| [Intervention](src/mnemos_intervention), [memory](src/mnemos_memory), and [reasoning](src/mnemos_reasoning) | Episode capture, SQLite storage, retrieval, validation, and advice |
| [Costmap layer](src/mnemos_costmap) | C++ Nav2 plugin that applies validated spatial preferences |
| [Evaluation](src/mnemos_evaluation), [experiments](experiments), and [scripts](scripts) | Trial ledger, fixtures, randomized study runner, and evidence checks |
| [Completion plan](plan.md) and [milestone record](MILESTONE_SUMMARY.md) | Acceptance criteria, executed runs, and remaining evidence |

## Contributing and citation

See the [contribution guide](CONTRIBUTING.md) for development instructions. To cite an experiment, credit **MNEMOS Contributors** and include the repository URL and the revision you ran. The audited warehouse study used [revision 7450120](https://github.com/ashmitsingh7/MNEMOS/tree/7450120187b1441aa4caf7c30b76605644addeb3). The project is distributed under the [Apache License 2.0](LICENSE).
