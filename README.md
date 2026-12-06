# MNEMOS

**Memory-Driven Navigation through Experience and Spatial Reasoning**

MNEMOS is a ROS 2 research platform for a simulated warehouse autonomous mobile robot (AMR). **When a person steers around an obstacle, what should the robot remember the next time it visits that aisle?** MNEMOS records the correction, checks it against the next lidar observation, and can use a validated memory to change the route Nav2 plans.

[Watch the warehouse delivery](#warehouse-delivery) · [See memory change a route](#how-memory-changes-a-route) · [Run it locally](#quickstart) · [Inspect the 320-trial study](#warehouse-study)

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
