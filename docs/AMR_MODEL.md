# Compact warehouse carrier model

MNEMOS uses an original, compact differential-drive AMR model. Its current visual shell has a light upper body, dark lower chassis, front safety marker, side status strips, exposed drive wheels, a payload deck, a lidar puck, and a forward RGB-D camera housing. Both Gazebo and RViz descriptions render the same named parts.

![Updated compact MNEMOS carrier in Gazebo](media/aws-warehouse-carrier.jpg)

The visual redesign keeps the previously tested 0.54 × 0.42 m chassis collision, 0.46 m wheel separation, 0.08 m wheel radius, mass, drive plugin, sensor positions, frame names, and ROS topics. It changes neither the navigation footprint nor the physics model. The visual design is original and contains no third-party robot mesh. It represents a compact carrier, not a MiR or another manufacturer's certified product.

The lidar remains at `(0.18, 0, 0.25)` m and the RGB-D camera at `(0.19, 0, 0.31)` m relative to `base_link`. Their visual housings end behind or below the sensor origins so the render geometry does not cover the apertures. See the [Gazebo model](../src/mnemos_simulation/worlds/mnemos_robot.sdf) and [RViz model](../src/mnemos_robot_description/urdf/mnemos.urdf).

Validation: `gz sdf -k` checks the Gazebo description, `colcon build --symlink-install --parallel-workers 2` builds the ROS packages, and `python3 -m unittest discover -s tests -v` checks the visual and sensor alignment alongside the existing suite. The AWS warehouse mission video is an engineering demonstration; its results are separate from the frozen warehouse study.
