# Baseline simulation runbook

Follow the [workspace setup and automated trial instructions](../README.md#build-the-workspace) from the repository root. Generate a fresh map after changing the sensor frames or grid settings. Existing PGM files retain the geometry captured when they were created.

## Diagnose a running simulation

In a second terminal, source the same ROS and workspace setup files and use the same ROS domain. During mapping, check that sensors are fresh and RTAB-Map publishes its grid.

```bash
ros2 topic echo /mnemos/slam_inputs_ready --once
ros2 topic hz /scan
ros2 topic info /rtabmap/map
```

During a seeded navigation trial, the map server publishes the saved grid on `/map`. AMCL estimates the robot pose from the lidar scan. NavFn plans the route and Regulated Pure Pursuit follows it. The collision monitor and command arbiter process velocity commands before Gazebo receives them.

```bash
ros2 run tf2_ros tf2_echo map base_footprint
ros2 topic echo /amcl_pose --once --qos-durability transient_local
ros2 topic info /plan
python3 scripts/check_command_safety.py
```

## Acceptance criteria

1. `/odom`, `/scan`, camera image/depth/image-info, and `/cmd_vel` bridge in
   the specified directions.
2. RTAB-Map publishes a usable occupancy map while the robot is teleoperated.
3. A saved map can be loaded by Nav2; AMCL owns `map -> odom` in navigation
   mode.
4. The robot reaches at least ten unobstructed goals and rejects or replans
   around newly observed obstacles. Record successes, failures, timing, and
   intervention count before making performance claims.
