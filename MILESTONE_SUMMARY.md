# MNEMOS Project Summary

## Initialization Phase (Complete)

### Environment Verified
- **OS**: Ubuntu 24.04.5 LTS (Noble Numbat)
- **Python**: 3.12.3
- **OpenCV**: 4.6.0
- **NumPy**: 1.26.4
- **Gazebo Sim**: 8.15.0 (Harmonic-compatible)
- **ROS 2**: Jazzy Jalisco (rclpy available)

### Repository
- **GitHub**: https://github.com/ashmitsingh7/MNEMOS
- **Commit**: e936d10 - Initial project structure and foundation
- **52 files** across all directories

### Core Deliverables
1. **Robot URDF**: `src/mnemos_robot_description/mnemos_diff_drive.urdf`
   - Differential-drive robot with 6 links, 3 continuous joints
   - RGB-D camera and IMU sensors
   - Validated XML structure

2. **Simulation Worlds**: 
   - `src/mnemos_simulation/worlds/lab_environment.world` - Laboratory with corridors, rooms, furniture
   - `src/mnemos_simulation/warehouse_environment.world` - Warehouse with aisles, storage racks, pallets

3. **Launch Infrastructure**: 
   - `src/mnemos_bringup/launch/robot_spawn.launch.py`

4. **Documentation (10 files)**:
   - `README.md`, `RESEARCH_PROBLEM.md`, `SYSTEM_ARCHITECTURE.md`
   - `DESIGN_DECISIONS.md`, `DECISIONS.md`, `INSTALLATION.md`
   - `TROUBLESHOOTING.md`, `GLOSSARY.md`, `PROJECT_OVERVIEW.md`
   - `ENVIRONMENT_AUDIT.md`

5. **Project Structure**:
   - `algorithms/` (8 subdirectories)
   - `experiments/` (5 experiment directories)
   - `src/mnemos_*` (13 ROS 2 package directories)
   - `config/`, `scripts/`, `tests/`, `results/`, `notebooks/`

### Research Problem
MNEMOS investigates: "Can a mobile robot interpret human navigation interventions, associate them with spatial and semantic context, store them as episodic experiences, and use those experiences to improve future autonomous navigation while recognizing when previously learned experiences are no longer valid?"

### Hypothesis
A navigation architecture combining spatial understanding, intervention interpretation, contextual episodic memory and memory validation can reduce repeated navigation mistakes and unnecessary human interventions.

### Five Experiments Planned
- **Experiment 1**: Conventional baseline (SLAM + Nav2)
- **Experiment 2**: Human intervention learning
- **Experiment 3**: Episodic memory
- **Experiment 4**: Memory validation (environment changes)
- **Experiment 5**: Ablation study (A through D configurations)

### Current Runtime Status (2026-12-02)

- ROS 2 Jazzy can discover `ros_gz_sim`, `rtabmap_ros`, and `nav2_bringup`.
- `colcon build --symlink-install` succeeds for all nine packages.
- Gazebo launched and spawned the robot; configured bridge topics appeared and the readiness monitor reported all SLAM inputs ready.
- RTAB-Map published a 106 × 59 occupancy grid at 0.05 m resolution during a short stationary run. This does not establish map quality.
- Nav2 is configured so controller output passes through the velocity smoother, collision monitor, and MNEMOS arbiter before `/cmd_vel` reaches Gazebo; live goal-command flow still needs acceptance.
- Added a scan-reactive mapping capture utility that exports occupancy grids directly to PGM/YAML, avoiding dependence on a one-shot map-saver subscription after the last map update.
- Added a single-goal Nav2 action runner, a seeded trial orchestrator, command-topic/arbiter checks, a planned A/B/C/D manifest, and an evidence-gated report generator.
- The trial ledger now migrates older databases, rejects duplicate configuration/scenario/seed cells, reports paired-seed intervals, and records whether collision sensing was actually available.
- C/D memory advice remains audit-only; it does not alter Nav2 plans. Its output can support retrieval/validation evaluation but cannot support a navigation-improvement claim.
- Nav2 goal completion, obstacle avoidance, collision-free trials, and the controlled experiments remain unverified.

### Next Milestone
**Milestone 3-4: Baseline SLAM and Navigation Integration**

The packages and launch paths are now present. Complete the following acceptance work:

1. **RTAB-Map SLAM Integration**:
   - Launch RTAB-Map with RGB-D camera
   - Demonstrate mapping and localization
   - Publish pose and map status
   - Verify TF tree includes map/odom frames

2. **Nav2 Navigation Stack Integration**:
   - Launch Nav2 bringup with map server
   - Demonstrate goal-based navigation
   - Test obstacle avoidance
   - Verify BT (Behavior Tree) execution

3. **Integration Test**:
   - Spawn robot in Gazebo with RTAB-Map online
   - Navigate to goal positions
   - Record paths and success rates
   - Document any issues or configurations needed

### Remaining Limitations
- Further Nav2 acceptance on 2026-12-03 fixed docking-server velocity ownership, explicit map-server YAML configuration, navigator lifecycle readiness, and the unresolved behavior-tree XML override. Seed 106 reached navigation execution and measured 0.314 m of odometry travel before aborting with action status 6; the planner reported no valid path from its localized pose to the goal. This is a failed trial, not navigation acceptance. Raw logs and the trial database remain local. Collision sensing was unobserved.
- Follow-up on 2026-12-03: headless rendering works with the native graphics configuration after removing `LIBGL_ALWAYS_SOFTWARE=1`. Scoped launch groups also prevent the SLAM database argument from leaking into cognitive nodes. A 40-second isolated mapping run completed and exported a 200 × 61 grid to `results/local/scoped/lab.yaml`, satisfying the capture utility's minimum 1 m odometry distance gate. `/odom` had exactly one publisher. Map quality and Nav2 navigation acceptance remain pending.
- Runtime acceptance attempts on 2026-12-03 exposed and fixed SLAM inheriting the episode database path and redundant visual odometry alongside wheel odometry. SLAM now uses an explicit separate `.db` path.
- Added optional headless Gazebo launch and shutdown propagation when Gazebo exits. Subsequent isolated runs still crashed in Mesa `driCreateNewScreen3`, including headless and explicit llvmpipe rendering. Logs are preserved under `results/local/headless/` and `results/local/llvmpipe/`. No map or successful navigation result was produced by these attempts.
- The offline suite now passes 65 tests, including a regression check for SLAM database and odometry ownership.
- Mapping was only smoke-checked while the robot was stationary; map quality is unknown.
- No saved map has passed Nav2 map loading and localization acceptance.
- No Nav2 goal completion or obstacle-avoidance trial has been recorded.
- No matched-seed A/B/C/D experiment data or performance claims are available.

### Next Steps
1. Teleoperate a mapping run, save and inspect the map, and correct any sensor/TF issues.
2. Load the saved map in Nav2, confirm localization, then verify that goals flow through the safety arbiter.
3. Record repeated baseline runs and preserve failures, bags, and trial-ledger entries.
4. Run the matched-seed A/B/C/D protocol before making research claims.

### Citation
If using MNEMOS in research, cite:
```
@misc{mnemos-project-2026,
  author = {MNEMOS Contributors},
  title = {MNEMOS: Memory-Driven Navigation through Experience and Spatial Reasoning},
  year = {2026},
  url = {https://github.com/ashmitsingh7/MNEMOS}
}
```
