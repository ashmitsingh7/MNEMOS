"""Launch Gazebo Harmonic, bridge its ROS interfaces, and publish robot frames."""
from pathlib import Path
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, SetEnvironmentVariable
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PythonExpression, EnvironmentVariable
from launch_ros.actions import Node


def generate_launch_description():
    sim_share = Path(get_package_share_directory('mnemos_simulation'))
    description_share = Path(get_package_share_directory('mnemos_robot_description'))
    bridge_config = Path(get_package_share_directory('mnemos_bringup')) / 'config' / 'bridge.yaml'
    world = LaunchConfiguration('world')
    use_sim_time = LaunchConfiguration('use_sim_time')
    seed = LaunchConfiguration('seed')

    gazebo = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(str(Path(get_package_share_directory('ros_gz_sim')) / 'launch' / 'gz_sim.launch.py')),
        launch_arguments={'gz_args': ['-r ', world, ' --seed ', seed,
            PythonExpression(["' -s --headless-rendering' if '",
                              LaunchConfiguration('headless'), "' == 'true' else ''"])],
                          'on_exit_shutdown': 'true'}.items(),
    )
    spawn = Node(
        package='ros_gz_sim', executable='create', output='screen',
        arguments=['-name', 'mnemos', '-file', str(sim_share / 'worlds' / 'mnemos_robot.sdf')],
    )
    bridge = Node(package='ros_gz_bridge', executable='parameter_bridge', output='screen',
                  parameters=[{'config_file': str(bridge_config)}])
    robot_description = (description_share / 'urdf' / 'mnemos.urdf').read_text()
    state_publisher = Node(
        package='robot_state_publisher', executable='robot_state_publisher', output='screen',
        parameters=[{'robot_description': robot_description, 'use_sim_time': use_sim_time}],
    )
    readiness = Node(package='mnemos_slam', executable='readiness_monitor', output='screen',
                     parameters=[{'use_sim_time': use_sim_time}])
    return LaunchDescription([
        DeclareLaunchArgument('world', default_value=str(sim_share / 'worlds' / 'warehouse.sdf'),
                              description='Absolute path to a Gazebo Harmonic SDF world.'),
        DeclareLaunchArgument('use_sim_time', default_value='true'),
        DeclareLaunchArgument('headless', default_value='false'),
        DeclareLaunchArgument('seed', default_value='1', description='Gazebo random seed for repeatable scenarios.'),
        SetEnvironmentVariable('GZ_SIM_RESOURCE_PATH', [str(sim_share / 'models'), os.pathsep,
            EnvironmentVariable('GZ_SIM_RESOURCE_PATH', default_value='')]),
        gazebo, bridge, state_publisher, spawn, readiness,
    ])
