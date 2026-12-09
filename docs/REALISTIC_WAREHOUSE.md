# Realistic warehouse environment

MNEMOS now supports `aws_warehouse`, a Gazebo Harmonic port of the [AWS RoboMaker Small Warehouse](https://github.com/aws-robotics/aws-robomaker-small-warehouse-world/tree/ee0af733315e78432408c3cd98d378ecee5f767c). It uses the source layout and textured meshes: pallet racks, cartons, bins, floor markings, a pallet jack, and warehouse walls. This is a logistics simulation asset set, not a surveyed digital twin of a particular facility.

![Live MNEMOS onboard camera in the imported warehouse](media/aws-warehouse-onboard.jpg)

[Watch the updated carrier traverse three warehouse waypoints](AWS_WAREHOUSE_DEMO.md). The narrated engineering run shows its onboard and external cameras, route, and adviser decisions.

## Selection and provenance

The AWS asset repository was selected because it has a permissive license, a matching occupancy map, and about 12 MB of local models. The alternative [dynamic logistics warehouse](https://github.com/belal-ibrahim/dynamic_logistics_warehouse) includes actors but targets Classic and uses GPL-2.0; its actor integration would require additional porting. [World Collection](https://github.com/mertgulerx/world-collection) offers Harmonic environments, but this integration uses the pinned AWS assets and map for traceable provenance.

The AWS repository is archived. MNEMOS imports its assets from `ros2` revision `ee0af733315e78432408c3cd98d378ecee5f767c`; it does not run the old RoboMaker/Classic launch stack. The [license](../src/mnemos_simulation/licenses/AWS-WAREHOUSE-LICENSE) and [asset hashes and modifications](../src/mnemos_simulation/licenses/AWS-WAREHOUSE-PROVENANCE.json) ship with the package. No runtime asset downloads are needed.

The port adds Harmonic physics, rendering, user-command, contact, scene, and IMU systems. It flattens model includes, resolves meshes through the installed package resource path, and removes invalid unused inertia from static scenery. Each collision link has contact sensing. The floor is named `ground` so ordinary wheel-floor contact is excluded from robot-obstacle collision counts.

The occupancy grid is the upstream `maps/005/map_rotated.png`, at 0.05 m resolution with origin (-7, -10.5). Its neighboring PGM is differently oriented and is not used. The map is an upstream mapping artifact, not an exact geometric raster of every mesh; the smoke run only verifies one route.

## Launch and drive

Build and source the workspace:

```bash
source /opt/ros/jazzy/setup.bash
colcon build --base-paths src --symlink-install --parallel-workers 2
source install/setup.bash
```

For manual capture with automatic localization initialization and a goal at (0, 4):

```bash
python3 scripts/capture_operator.py results/local/aws-manual-8005 \
  --seed 8005 --environment aws_warehouse --scenario familiar_clear --ui lidar_fpv
```

The lidar console uses WASD, Shift, Space, and R. Use a fresh output directory. The new environment records memories under `aws-warehouse-v1`, separate from `warehouse-v1`.

For an interactive world with Nav2 running, use `ros2 launch mnemos_bringup realistic_warehouse.launch.py`. Initialize AMCL at (0, 0, 0) and send a goal through your preferred Nav2 client. This launch disables memory advice by default because old-map memories are not appropriate for the new layout.

For an automatic headless smoke run:

```bash
repo="$PWD"
run=$(mktemp -d "$repo/results/local/aws-smoke-XXXXXX")
(
  cd "$run" || exit 1
  ROS_DOMAIN_ID=99 GZ_PARTITION="${run##*/}" python3 "$repo/scripts/run_seeded_trial.py" \
    --environment aws_warehouse --configuration A_baseline --scenario familiar_clear \
    --seed 8004 --map-session-id aws-warehouse-v1 \
    --map "$repo/src/mnemos_simulation/maps/aws_warehouse.yaml" \
    --goal "$repo/experiments/fixtures/aws_warehouse/goal.json" \
    --initial-pose 0 0 0 --headless --goal-timeout 120 --database trial.sqlite3
)
```

The earlier traffic cart controller has coordinates and a world name specific to the original warehouse. Traffic scenarios are deliberately rejected for this new environment until they have a dedicated fixture and protocol. The original `warehouse` and frozen result directories are preserved.

## Validation

All 10 packages built and all 87 tests passed, including mesh/texture resolution, collision observation setup, clear start/goal map cells, and the traffic guard. `gz sdf -k` accepted the port.

Engineering smoke seed 8004 reached its goal in 25.432 s, traveled 3.975 m by odometry, and recorded zero contacts with contact observation active. The [report](../results/aws-warehouse-smoke/report.json) also records the earlier failed porting attempts. This is one simulation integration check; it does not complete Step 12 generalization or establish navigation reliability across this warehouse.
