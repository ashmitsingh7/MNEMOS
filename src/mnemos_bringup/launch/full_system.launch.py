"""Compose one simulation with optional SLAM, Nav2, and cognitive nodes."""
from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, GroupAction, IncludeLaunchDescription
from launch.conditions import IfCondition, UnlessCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import AndSubstitution, IfElseSubstitution, LaunchConfiguration


def generate_launch_description():
    bringup_share = Path(get_package_share_directory('mnemos_bringup'))
    simulation_share = Path(get_package_share_directory('mnemos_simulation'))
    use_sim_time = LaunchConfiguration('use_sim_time')
    map_path = LaunchConfiguration('map')
    seed = LaunchConfiguration('seed')
    world = LaunchConfiguration('world')
    with_intervention_recorder = LaunchConfiguration('with_intervention_recorder')
    with_memory_advisor = LaunchConfiguration('with_memory_advisor')
    enable_memory_validation = LaunchConfiguration('enable_memory_validation')
    with_costmap_audit = LaunchConfiguration('with_costmap_audit')
    database_path = LaunchConfiguration('database_path')
    simulation = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(str(bringup_share / 'launch' / 'simulation.launch.py')),
        launch_arguments={'use_sim_time': use_sim_time, 'seed': seed, 'world': world,
                          'headless': LaunchConfiguration('headless')}.items(),
    )
    slam = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(str(bringup_share / 'launch' / 'slam.launch.py')),
        condition=UnlessCondition(LaunchConfiguration('with_navigation')),
        launch_arguments={'use_sim_time': use_sim_time,
                          'database_path': LaunchConfiguration('slam_database_path')}.items(),
    )
    cognitive = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(str(bringup_share / 'launch' / 'cognitive.launch.py')),
        launch_arguments={
            'map_session_id': LaunchConfiguration('map_session_id'),
            'with_intervention_recorder': with_intervention_recorder,
            'with_memory_advisor': with_memory_advisor,
            'with_costmap_audit': with_costmap_audit,
            'enable_memory_validation': enable_memory_validation,
            'database_path': database_path,
            'bag_reference': LaunchConfiguration('bag_reference'),
        }.items(),
    )
    navigation = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(str(bringup_share / 'launch' / 'navigation.launch.py')),
        condition=IfCondition(LaunchConfiguration('with_navigation')),
        launch_arguments={
            'memory_enabled': AndSubstitution(with_memory_advisor, enable_memory_validation),
            'map_session_id': LaunchConfiguration('map_session_id'),
            'map': map_path, 'use_sim_time': use_sim_time, 'with_simulation': 'false',
            'nav2_params': LaunchConfiguration('nav2_params'),
        }.items(),
    )
    return LaunchDescription([
        DeclareLaunchArgument('use_sim_time', default_value='true'),
        DeclareLaunchArgument('seed', default_value='1'),
        DeclareLaunchArgument('headless', default_value='false'),
        DeclareLaunchArgument('world', default_value=str(simulation_share / 'worlds' / 'warehouse.sdf')),
        DeclareLaunchArgument('with_navigation', default_value='false'),
        DeclareLaunchArgument('map', default_value=str(simulation_share / 'maps' / 'warehouse.yaml'),
                              description='Saved map YAML, required when with_navigation:=true.'),
        DeclareLaunchArgument('nav2_params', default_value=str(bringup_share / 'config' / 'nav2_params.yaml')),
        DeclareLaunchArgument('map_session_id', default_value=IfElseSubstitution(
            LaunchConfiguration('with_navigation'), map_path, 'default')),
        DeclareLaunchArgument('with_intervention_recorder', default_value='true'),
        DeclareLaunchArgument('with_memory_advisor', default_value='true'),
        DeclareLaunchArgument('with_costmap_audit', default_value='true'),
        DeclareLaunchArgument('enable_memory_validation', default_value='true'),
        DeclareLaunchArgument('bag_reference', default_value=''),
        DeclareLaunchArgument('database_path', default_value='~/.ros/mnemos_episodes.sqlite3'),
        DeclareLaunchArgument('slam_database_path', default_value='~/.ros/mnemos_slam.db'),
        GroupAction([simulation]), GroupAction([slam]),
        GroupAction([cognitive]), GroupAction([navigation]),
    ])
