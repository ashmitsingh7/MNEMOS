# MNEMOS

**Memory-Driven Navigation through Experience and Spatial Reasoning**

MNEMOS is a ROS 2 research platform for studying how a mobile robot can learn from human corrections. Consider an operator steering around a box in a familiar passage. The robot records the intervention alongside its pose and lidar scan. When it returns, it can retrieve the episode and check whether the box is still there before recommending that the passage be avoided again.

## Project status

| Capability | Evidence |
| --- | --- |
| Mapping | A 32-second Gazebo lab run produced a 184 × 187 occupancy grid at 0.05 m per cell. The Nav2 map server loaded the exported map. |
| Navigation | AMCL and Nav2 reached the one-metre baseline goal and a two-metre goal with a box at the route midpoint. Final Gazebo positions were within 0.19 m of both targets. |
| Memory | Intervention recording, SQLite storage, retrieval, validation, and an optional bounded global costmap layer are implemented. Memory advice stays disabled by default and applies only to validated free-space regions in the matching map session. |
| Evaluation | Mapping, navigation, collision observation, startup and deterministic costmap route checks have passed in simulation. The controlled comparison of navigation and memory configurations is pending. |

The [milestone record](MILESTONE_SUMMARY.md) lists the simulation conditions. The [completion plan](plan.md) gives the acceptance checks and their results.

## How it works

1. **Map and navigate.** Gazebo simulates a differential-drive robot with lidar, an RGB-D camera, an IMU, and wheel odometry. RTAB-Map builds the occupancy grid. In navigation mode, AMCL localizes the robot against a saved grid and Nav2 plans and controls motion.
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

**1. Capture a map.** This starts a headless simulation, drives the robot using lidar clearance, and exports the latest occupancy grid once the motion and sensor checks pass. The YAML file, PGM image, and launch log are written together. The verified run used native graphics with `LIBGL_ALWAYS_SOFTWARE` unset.

```bash
python3 scripts/capture_mapping_run.py \
  --output results/local/lab/lab.yaml --seed 1 --duration 32
```

**2. Select a goal.** Inspect the PGM and use the origin and resolution in the YAML to choose a reachable point in observed free space. Coordinates are in metres in the map frame and yaw is in radians. The following values reproduce the target used in trial 106, which exercises localization, planning, and control in the clear lab.

```bash
echo '{"x": 1.0, "y": 0.0, "yaw": 0.0}' > results/local/lab/goal.json
```

**3. Start the baseline.** The runner launches a fresh simulation, checks ownership of the velocity command topic, initializes localization, and submits the goal. It records the Nav2 outcome, elapsed time, odometry distance, and interventions in SQLite.

```bash
python3 scripts/run_seeded_trial.py \
  --configuration A_baseline --scenario familiar_clear --seed 106 \
  --map results/local/lab/lab.yaml --goal results/local/lab/goal.json \
  --initial-pose 0 0 0 --headless
```

Read the printed `success` field for the navigation outcome. The runner can exit normally after recording a failed goal. The default ledger is `results/trials.sqlite3`, and launch logs are under `results/runtime_logs/`. Collision counts require a separate observation.

## Experiment design

The protocol compares four configurations on the same simulator seeds across a familiar clear route, a temporary blockage, a cleared passage, and a novel obstacle. It specifies at least 20 trials per configuration and scenario, for a minimum of 320 trials.

| Configuration | Enabled behavior |
| --- | --- |
| A · Baseline | Conventional Nav2 navigation |
| B · Interpretation | A plus human intervention recording |
| C · Episodic memory | B plus retrieval of prior episodes |
| D · Validated memory | C plus checks against current observations |

The protocol tracks goal success, interventions, travel time, path length, and observed collisions. Labeled cases support separate measures of retrieval precision, abstention on contradictory evidence, and stale memory reuse. While memory output is advisory, the C and D runs can evaluate those decisions. Measuring their effect on motion requires the planned Nav2 integration.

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
