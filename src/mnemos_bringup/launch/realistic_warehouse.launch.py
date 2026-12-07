"""MNEMOS navigation in the locally bundled AWS warehouse asset port."""
from pathlib import Path
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration


def generate_launch_description():
    bringup = Path(get_package_share_directory('mnemos_bringup'))
    simulation = Path(get_package_share_directory('mnemos_simulation'))
    return LaunchDescription([
        DeclareLaunchArgument('headless', default_value='false'),
        DeclareLaunchArgument('seed', default_value='8002'),
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(str(bringup / 'launch/full_system.launch.py')),
            launch_arguments={
                'world': str(simulation / 'worlds/aws_warehouse.sdf'),
                'map': str(simulation / 'maps/aws_warehouse.yaml'),
                'map_session_id': 'aws-warehouse-v1',
                'with_navigation': 'true',
                'with_memory_advisor': 'false',
                'headless': LaunchConfiguration('headless'),
                'seed': LaunchConfiguration('seed'),
            }.items()),
    ])
