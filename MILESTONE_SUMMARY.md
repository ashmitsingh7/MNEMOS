# Simulation milestones

## Localization and navigation · 2026-12-03

The reference lab runs use Ubuntu 24.04, ROS 2 Jazzy, Gazebo Harmonic, RTAB-Map, AMCL, and Nav2. See the [README](README.md#run-a-simulation-trial) for commands and the [baseline runbook](docs/BASELINE_RUNBOOK.md) for diagnostics.

The initial map marked the start and the entire sampled one-metre route as occupied. The RGB-D bridge now labels camera data with the optical frame. RTAB-Map builds its 2D occupancy grid from the same lidar geometry that AMCL uses. The 32-second mapping run on seed 1 recorded 2.98 m of wheel odometry and exported a 184 × 187 grid at 0.05 m per cell. Regenerate older maps in a fresh output directory to use this geometry.

NavFn plans through observed free space. Regulated Pure Pursuit tracks the path with collision checking enabled, and the command arbiter owns the final velocity topic. The wheel joint axes are defined in model coordinates, with low-friction supports fore and aft. The trial runner records Gazebo's world-frame pose at the end of each run so wheel slip and localization error are visible independently of the ROS action result.

### Baseline trials

Each trial started at the world origin on the same saved map. For the blockage scenario, the generated world placed a 0.5 m box at (1, 0) between the start and the target. “Reached” is the Nav2 action outcome. Endpoint error is the distance from the requested goal to the final Gazebo position. The controller checks a 0.20 m position tolerance against its **estimated** pose. This can differ from the world-frame measurement. Collision counts were unobserved.

| Seed | Scenario | Goal (x, y), m | Outcome | Duration, s | Odometry, m | Endpoint error, m |
| ---: | --- | --- | --- | ---: | ---: | ---: |
| 106 | familiar_clear | (1.0, 0.0) | Reached | 5.8 | 0.82 | 0.181 |
| 111 | temporary_blockage | (2.0, 0.0) | Reached | 18.2 | 2.59 | 0.160 |
| 112 | familiar_clear | (0.8, -0.4) | Reached | 6.1 | 0.71 | 0.201 |
| 113 | familiar_clear | (1.2, 0.25) | Reached | 7.6 | 1.06 | 0.185 |
| 114 | familiar_clear | (1, -0.6) | Reached | 6.6 | 0.99 | 0.205 |
| 115 | familiar_clear | (0.8, 0.3) | Reached | 5.7 | 0.71 | 0.189 |
| 116 | familiar_clear | (1.6, -0.4) | Reached | 8.1 | 1.52 | 0.150 |
| 117 | familiar_clear | (1.4, -0.2) | Failed | 30.1 | 0.00 | 1.414 |
| 118 | familiar_clear | (1.25, 0.45) | Reached | 9.6 | 1.19 | 0.230 |
| 119 | familiar_clear | (0.75, -0.75) | Reached | 8.7 | 0.89 | 0.198 |
| 120 | familiar_clear | (1.8, 0.1) | Reached | 8.3 | 1.64 | 0.166 |
| 117 | familiar_clear | (1.4, -0.2) | Reached | 8.4 | 1.26 | 0.156 |

Seed 117 initially timed out while waiting for the action server before initializing AMCL. With initialization moved ahead of that wait, the same goal and seed completed in a fresh run. These are engineering acceptance runs. The matched-seed A/B/C/D study and collision instrumentation are pending.

Earlier debugging also included a failed attempt with the original depth grid, a timeout with the previous local controller, and a blocked-route action success with the old wheel axes that disagreed with Gazebo position. Two concurrent launches during validation were interrupted after sharing a ROS domain and reporting conflicting clocks. The table covers isolated runs with the corrected wheel model and lidar grid.

## Obstacle route follow-up · 2026-12-03

A fresh temporary-blockage world placed the movable box at the midpoint of the two-metre route. Nav2 completed the goal in 14.1 seconds with 2.58 m of odometry travel. The trial ledger is local at `results/local/aligned/obstacle_trials.sqlite3`. The action success and route length do not measure physical contacts; live contact sensing was verified separately in the collision instrumentation follow-up below.

## Human override integration · 2026-12-03

A live isolated Gazebo run passed `scripts/check_command_safety.py --exercise`. The arbiter remained the sole `/cmd_vel` publisher, honored autonomy and human override, stopped when commands became stale, and enforced its speed limit. A sustained human turn against a forward command emitted intervention event `2991268b-2b78-4535-8051-40c385994b82`. The recorder stored it as an `avoid` episode with 0.90 confidence and 0.61 m nearest lidar return in the default local SQLite store. The test sent synthetic ROS commands and did not test a human keyboard or joystick. No collision sensor was active.

## Repeatability check · 2026-12-03

Two more clear-route seeds (231 and 232) reached (0.8, -0.4) m in 6.2 and 6.5 seconds. Two more midpoint-blockage seeds produced one successful goal on seed 234 in 19.9 seconds with 2.65 m of odometry travel and one seed 233 startup timeout while waiting for AMCL. The failed row remains in the ledger. These four runs are a small engineering repeatability check, not the 20-per-cell controlled study. Collision sensing was unavailable, so collision fields remain unobserved.

## Collision instrumentation work · 2026-12-03

The first robot-mounted contact sensor did not advertise after the robot was dynamically spawned into Gazebo. Contact sensors are now attached to the static and movable obstacle models loaded with the world; their shared `/mnemos/contact` stream is bridged as `ros_gz_interfaces/msg/Contacts`. A controlled full-system run drove the robot into the movable box and captured the pair `movable_box::link::c` ↔ `mnemos::base_link::body_collision` through ROS. The same stream includes persistent box-to-ground contacts, so the trial runner now counts only robot-to-environment pairs and debounces each pair across sensor publishers. Earlier ledger rows, including seed 235, remain unobserved because they were recorded before the sensor stream worked. New trial-ledger counts should be checked in the next Nav2 blockage run.
