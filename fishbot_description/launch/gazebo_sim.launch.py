import os
import launch
import launch_ros
from ament_index_python.packages import get_package_prefix, get_package_share_directory
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.actions import IncludeLaunchDescription, DeclareLaunchArgument, \
    SetEnvironmentVariable, TimerAction, ExecuteProcess, RegisterEventHandler
from launch.event_handlers import OnProcessExit
from launch_ros.actions import Node
from launch.substitutions import LaunchConfiguration, Command
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    robot_name_in_model = "fishbot"
    urdf_tutorial_path = get_package_share_directory('fishbot_description')
    fishbot_description_prefix = get_package_prefix('fishbot_description')
    generate_sdf_script = os.path.join(
        fishbot_description_prefix, 'lib', 'fishbot_description', 'generate_sdf.py')
    default_model_path = urdf_tutorial_path + '/urdf/fishbot/fishbot.urdf.xacro'
    default_world_path = urdf_tutorial_path + '/world/custom_room.world'

    action_declare_arg_mode_path = DeclareLaunchArgument(
        name='model',
        default_value=str(default_model_path),
        description='URDF 的绝对路径'
    )

    robot_description = ParameterValue(
        Command(['xacro ', LaunchConfiguration('model')]),
        value_type=str
    )

    robot_state_publisher_node = Node(
        package='robot_state_publisher',
        executable='robot_state_publisher',
        parameters=[{
            'robot_description': robot_description,
            'use_sim_time': True
        }]
    )

    # 生成 SDF（保留 Gazebo 传感器标签）
    sdf_output = os.path.join(urdf_tutorial_path, 'urdf', 'fishbot', 'fishbot.sdf')
    generate_sdf_cmd = ExecuteProcess(
        cmd=['python3',
             generate_sdf_script,
             default_model_path, sdf_output],
        output='screen'
    )

    # 兼容 Gazebo Classic (~/.gazebo/models) 和 Harmonic (~/.gz/models)
    model_paths = []
    for p in [os.path.expanduser("~/.gz/models"), os.path.expanduser("~/.gazebo/models")]:
        if os.path.isdir(p):
            model_paths.append(p)
    old_gz_path = os.environ.get('GZ_SIM_RESOURCE_PATH', '')
    if old_gz_path:
        model_paths.append(old_gz_path)
    new_gz_path = ':'.join(model_paths)
    set_model_path_env = SetEnvironmentVariable(
        name="GZ_SIM_RESOURCE_PATH",
        value=new_gz_path
    )

    bridge_node = Node(
        package='ros_gz_bridge',
        executable='parameter_bridge',
        parameters=[{'config_file': os.path.join(urdf_tutorial_path, 'config', 'ros_gz_bridge.yaml')}],
        output='screen'
    )

    launch_gazebo = IncludeLaunchDescription(
        PythonLaunchDescriptionSource([get_package_share_directory(
            'ros_gz_sim'), '/launch', '/gz_sim.launch.py']),
        launch_arguments=[
            ('gz_args', '-r ' + default_world_path),
            ('on_exit_shutdown', 'true')
        ]
    )

    # SDF 生成后再 spawn
    spawn_entity_node = Node(
        package='ros_gz_sim',
        executable='create',
        arguments=['-name', robot_name_in_model, '-file', sdf_output],
        output='screen',
    )

    static_tf_laser = Node(
        package='tf2_ros',
        executable='static_transform_publisher',
        arguments=['0', '0', '0', '0', '0', '0',
                   'laser_link', 'fishbot/base_footprint/laserscan'],
        output='screen'
    )

    static_tf_camera = Node(
        package='tf2_ros',
        executable='static_transform_publisher',
        arguments=['0', '0', '0', '0', '0', '0',
                   'camera_optical_link', 'fishbot/base_footprint/rgbd_camera'],
        output='screen'
    )

    static_tf_imu = Node(
        package='tf2_ros',
        executable='static_transform_publisher',
        arguments=['0', '0', '0', '0', '0', '0',
                   'imu_link', 'fishbot/base_footprint/imu_sensor'],
        output='screen'
    )

    twist_stamper_node = Node(
        package='fishbot_description',
        executable='twist_stamper.py',
        output='screen'
    )

    joint_state_broadcaster_spawner = Node(
        package='controller_manager',
        executable='spawner',
        arguments=['fishbot_joint_state_broadcaster', '--controller-manager', '/controller_manager'],
        output='screen'
    )

    diff_drive_controller_spawner = Node(
        package='controller_manager',
        executable='spawner',
        arguments=['fishbot_diff_drive_controller', '--controller-manager', '/controller_manager'],
        output='screen'
    )

    # SDF 生成完成后才 spawn 机器人
    spawn_after_gen = RegisterEventHandler(
        OnProcessExit(
            target_action=generate_sdf_cmd,
            on_exit=[spawn_entity_node],
        )
    )

    return launch.LaunchDescription([
        generate_sdf_cmd,
        set_model_path_env,
        action_declare_arg_mode_path,
        robot_state_publisher_node,
        bridge_node,
        launch_gazebo,
        spawn_after_gen,
        twist_stamper_node,
        static_tf_laser,
        static_tf_camera,
        static_tf_imu,
        TimerAction(period=8.0, actions=[joint_state_broadcaster_spawner]),
        TimerAction(period=12.0, actions=[diff_drive_controller_spawner]),
    ])
