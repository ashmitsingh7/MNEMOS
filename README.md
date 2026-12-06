# MNEMOS

**Memory-Driven Navigation through Experience and Spatial Reasoning**

MNEMOS is a ROS 2 research platform for a simulated warehouse autonomous mobile robot (AMR) that learns from operator corrections. The differential-drive carrier has a 0.54 × 0.42 m chassis and a flat load deck. It navigates picking aisles between pallet racks and a receiving dock. Consider an operator steering around a box in a familiar passage. The robot records the intervention alongside its pose and lidar scan. When it returns, it can retrieve the episode and check whether the box is still there before recommending that the passage be avoided again.

Watch the carrier clear a blocked aisle, turn toward receiving, and reach its third waypoint in the north aisle. The narrated replay pairs four Gazebo camera feeds with the recorded Nav2 plan, localization trace, and memory decisions. [Watch the warehouse delivery (MP4, 2 min 45 s)](docs/media/warehouse-delivery.mp4?raw=true)

## Project status

| Capability | Evidence |
| --- | --- |
| Mapping | A 32-second Gazebo lab run produced a 184 × 187 occupancy grid at 0.05 m per cell. The Nav2 map server loaded the exported map. |
| Navigation | AMCL and Nav2 reached the one-metre baseline goal and a two-metre goal with a box at the route midpoint. Final Gazebo positions were within 0.19 m of both targets. |
| Memory | Intervention recording, SQLite storage, retrieval, validation, and an optional bounded global costmap layer are implemented. Memory advice stays disabled by default and applies only to validated free-space regions in the matching map session. |
| Evaluation | Mapping, navigation, collision observation, startup and deterministic costmap route checks have passed in simulation. The warehouse AMR reached 319 of 320 simulated delivery goals. Collision sensing was active in all 320 trials and recorded zero events. The study used a scripted warehouse avoidance episode. [Trial outcomes](results/warehouse-step6/outcomes.csv) · [Final audit](results/warehouse-step6/audit.json) |

The [milestone record](MILESTONE_SUMMARY.md) lists the simulation conditions. The [completion plan](plan.md) gives the acceptance checks and their results.

## How it works

1. **Map and navigate.** Gazebo simulates the differential-drive AMR with lidar, an RGB-D camera, an IMU, and wheel odometry. RTAB-Map builds the occupancy grid. In navigation mode, AMCL localizes the robot against a saved grid and Nav2 plans and controls motion.
2. **Capture a correction.** The command arbiter gives an explicit human override priority and publishes the final velocity on `/cmd_vel`. The recorder compares the human and autonomous commands and stores an episode with its spatial context, candidate interpretation, confidence, and supporting observations.
3. **Recall and validate.** The adviser retrieves episodes with similar context, checks them against current observations, and abstains when the evidence conflicts. Its explanation and bounded cost suggestion are available on `/mnemos/memory_advice` and `/mnemos/memory_cost_bias`.

## Build the workspace

The reference environment uses Ubuntu 24.04, ROS 2 Jazzy, and Gazebo Harmonic. Start with Jazzy, `colcon`, and an initialized `rosdep` installation. The package manifests declare the ROS–Gazebo bridge, RTAB-Map launch, Nav2 bringup, and other workspace dependencies.

```bash
git clone https://github.com/ashmitsingh7/MNEMOS.git
cd MNEMOS
source /opt/ros/jazzy/setup.bash
rosdep update
rosdep install --from-paths src --ignore-src --rosdistro jazzy -y
colcon build --symlink-install
source install/setup.bash
python3 -m unittest discover -s tests -v
```

Run the commands below from the repository root with both setup files sourced.

## Run a simulation trial

The default Gazebo world is a 14 × 10 m warehouse. The packaged 5 cm occupancy grid includes walls, pallet racks and the receiving dock. Movable freight appears in the live lidar scan. To watch a delivery through a blocked aisle, run the following from the sourced workspace. Add `--headless` for an unattended trial.

```bash
python3 scripts/run_seeded_trial.py \
  --configuration A_baseline --scenario temporary_blockage --seed 906 \
  --environment warehouse --map src/mnemos_simulation/maps/warehouse.yaml \
  --goal experiments/fixtures/warehouse/goal.json --initial-pose 0 0 0
```

The runner starts AMCL at the aisle entrance and submits a delivery goal at (3.2, 0.1) m. Inspect the ledger's `success`, `collision_observed` and `collision_events` fields for the outcome. Step 6 freezes a separate randomized manifest, immutable inputs and a common warehouse memory for C and D. The [study workflow](plan.md#steps-6-and-7) includes the unattended runner and progress command.

## Experiment design

The protocol compares four configurations on the same simulator seeds across a familiar clear route, a temporary blockage, a cleared passage, and a novel obstacle. It specifies at least 20 trials per configuration and scenario, for a minimum of 320 trials.

| Configuration | Enabled behavior |
| --- | --- |
| A · Baseline | Conventional Nav2 navigation |
| B · Interpretation | A plus human intervention recording |
| C · Episodic memory | B plus retrieval of prior episodes |
| D · Validated memory | C plus checks against current observations |

The protocol tracks goal success, interventions, travel time, path length, and observed collisions. Labeled cases support separate measures of retrieval precision, abstention on contradictory evidence, and stale memory reuse. Configuration D passes validated spatial advice to the Nav2 global costmap. The experiment records its navigation outcomes alongside the other three configurations.

## Repository guide

| Resource | Contents |
| --- | --- |
| [ROS packages](src/) | Robot description, simulation, launch files, control, intervention capture, memory, reasoning, and evaluation |
| [Baseline runbook](docs/BASELINE_RUNBOOK.md) | Simulation bringup and sensor checks |
| [Cognitive architecture](docs/COGNITIVE_ARCHITECTURE.md) | Episode contents, retrieval, validation, and command arbitration |
| [Experiment guide](docs/EXPERIMENTATION.md) and [ablation protocol](experiments/protocols/mnemos_ablation.yaml) | Trial design, metrics, and acceptance criteria |
| [Workflow scripts](scripts/) | Map capture, goal execution, command checks, dataset evaluation, and reporting |
| [Contributing](CONTRIBUTING.md) | Development and contribution guidance |

MNEMOS is licensed under the [Apache License 2.0](LICENSE). To cite the software, credit MNEMOS Contributors and include the repository URL and the commit used for the experiment.
