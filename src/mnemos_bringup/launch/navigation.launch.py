"""Run Nav2 against a saved map and an already running robot simulation."""
from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, GroupAction, IncludeLaunchDescription, SetEnvironmentVariable
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import EnvironmentVariable, LaunchConfiguration
from launch_ros.actions import SetRemap
from nav2_common.launch import RewrittenYaml


def generate_launch_description():
    bringup_share = Path(get_package_share_directory('mnemos_bringup'))
    nav2_launch = Path(get_package_share_directory('nav2_bringup')) / 'launch' / 'bringup_launch.py'
    params = bringup_share / 'config' / 'nav2_params.yaml'
    nav2_params = LaunchConfiguration('nav2_params')
    map_path = LaunchConfiguration('map')
    configured_params = RewrittenYaml(
        source_file=nav2_params, param_rewrites={'yaml_filename': map_path,
            'memory_enabled': LaunchConfiguration('memory_enabled'),
            'memory_session': LaunchConfiguration('map_session_id')},
        convert_types=True)
    use_sim_time = LaunchConfiguration('use_sim_time')
    with_simulation = LaunchConfiguration('with_simulation')
    seed = LaunchConfiguration('seed')
    simulation = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(str(bringup_share / 'launch' / 'simulation.launch.py')),
        condition=IfCondition(with_simulation),
        launch_arguments={'use_sim_time': use_sim_time, 'seed': seed}.items(),
    )
    nav2 = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(str(nav2_launch)),
        launch_arguments={'map': map_path, 'params_file': configured_params, 'use_sim_time': use_sim_time,
                          'autostart': 'true', 'use_composition': 'False'}.items(),
    )
    return LaunchDescription([
        DeclareLaunchArgument('memory_enabled', default_value='false'),
        DeclareLaunchArgument('map', description='Absolute path to a Nav2 map YAML file.'),
        DeclareLaunchArgument('nav2_params', default_value=str(params),
                              description='Nav2 parameter file; defaults to the packaged profile.'),
        DeclareLaunchArgument('map_session_id', default_value=map_path),
        DeclareLaunchArgument('use_sim_time', default_value='true'),
        DeclareLaunchArgument('with_simulation', default_value='false',
                              description='Also start simulation (only for a standalone Nav2 session).'),
        DeclareLaunchArgument('seed', default_value='1'),
        SetRemap(src='docking_server:cmd_vel', dst='cmd_vel_nav'),
        simulation,
        GroupAction([
            SetEnvironmentVariable(
                'FASTRTPS_DEFAULT_PROFILES_FILE',
                EnvironmentVariable('FASTRTPS_DEFAULT_PROFILES_FILE',
                                    default_value=str(bringup_share / 'config' / 'nav2_fastdds.xml'))),
            nav2,
        ]),
    ])
