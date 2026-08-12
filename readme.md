———

  # ROS 2 Jazzy + Gazebo Harmonic — fishbot_description 迁移交接文档

  ## 用户目标

  学习 ROS 2 导航（Navigation2），需要一个在 Gazebo 仿真中可用的两轮差速机器人，
  具备激光雷达、IMU、深度相机（RGB-D）传感器。教材案例代码基于 ROS 2 Humble +
  Gazebo Classic，需要迁移到用户本地环境（ROS 2 Jazzy + Gazebo Harmonic）。

  ## 用户环境

   项目        版本
  ━━━━━━━━━━  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
   OS          Ubuntu 24.04 Noble
  ──────────  ───────────────────────────────────────────────────────
   ROS 2       Jazzy Jalisco
  ──────────  ───────────────────────────────────────────────────────
   Gazebo      Harmonic (gz-sim8, 通过 ros-jazzy-gz-sim-vendor 安装)
  ──────────  ───────────────────────────────────────────────────────
   工作空间    /home/qgq/ros2bookcode/chapt6/chapt6_ws
  ──────────  ───────────────────────────────────────────────────────
   包名        fishbot_description

  ## 架构总览

  ### 数据流

  xacro → URDF → gz sdf → SDF 文件 → ros_gz_sim create -file → Gazebo 模型

  传感器数据:
    Gazebo Transport → ros_gz_bridge → ROS topics
    IMU:    Gazebo /imu              → ROS /imu
    激光:   Gazebo /laser_scan       → ROS /scan
    深度图: Gazebo ...rgbd_camera/depth_image → ROS /camera/depth/image_raw
    彩色图: Gazebo ...rgbd_camera/image       → ROS /camera/color/image_raw
    点云:   Gazebo ...rgbd_camera/points      → ROS /camera/depth/points

  控制:
    /cmd_vel (Twist) → twist_stamper.py → /fishbot_diff_drive_controller/cmd_vel
    (TwistStamped) → diff_drive_controller → 控制轮子

  里程计和关节状态:
    gz_ros2_control → joint_state_broadcaster → /joint_states
                   → diff_drive_controller → /odom

  ### 关键架构决策

  1. 保留 ros2_control：不用 Gazebo 内置的 libgz-sim-diff-drive-system.so，而是
     通过 gz_ros2_control + diff_drive_controller 控制。这样可以一套配置在仿真和
     真机间切换。

  2. SDF 生成管线：不直接用 -topic /robot_description spawn（因为
     robot_state_publisher 会剥离 <gazebo> 标签），而是通过 generate_sdf.py 脚
     本：xacro → gz sdf -p → 修正后的 SDF → -file spawn。

  3. 传感器纯 SDF 原生：不用 ROS 侧传感器插件（libgz_ros_ray_sensor.so 等在
     Jazzy 中不存在），传感器在 SDF 的 <link> 内原生定义，数据通过 ros_gz_bridge
     桥接到 ROS。

  4. World 文件显式加载系统插件：Harmonic 不会自动注入 Sensors/Physics 等系统，
     必须在 world SDF 中显式声明。

  ## 已完成的关键修复（按时间顺序）

  ### 1. 插件库和类名修复 (fishbot.ros2_control.xacro)

  - 库名：libgazebo_ros2_control.so → libgz_ros2_control-system.so（注意 -system
    后缀）

  - Hardware plugin：gazebo_ros2_control/GazeboSystem → gz_ros2_control/
    GazeboSimSystem

  - Gazebo world plugin：name="gazebo_ros2_control" →
    name="gz_ros2_control::GazeboSimROS2ControlPlugin"（必须精确匹配库中导出的类
    名）

  - 移除了冲突的 cmd_vel_unstamped remapping（Jazzy diff_drive_controller 用
    TwistStamped 接口）

  - 保留 odom remapping：/fishbot_diff_drive_controller/odom:=/odom

  ### 2. 传感器定义重写 (gazebo_sensor_plugin.xacro)

  - 删除了所有 <plugin filename="libgz_ros_*.so">（这些库在 Jazzy 中不存在）
  - 激光：type="ray" → type="gpu_lidar"（Harmonic 不支持 CPU ray），<ray> →
    <lidar>

  - 深度相机：type="depth" → type="depth_camera" → 最终改为
    type="rgbd_camera"（需要同时产出彩色图和深度图）

  - 加入了 <topic>laser_scan</topic> 和 <topic>imu</topic> 标签
  - 保留了噪音模型配置（IMU 的 angular_velocity 和 linear_acceleration 噪声）

  ### 3. World 文件升级 (custom_room.world)

  - SDF 版本：1.7 → 1.8（匹配 ros_gz_sim_demos/default.sdf 的格式）
  - 删除了 <state> 块（Classic 遗留的仿真状态快照）
  - 显式加载了 6 个系统插件（参考 default.sdf）：

    <plugin name='gz::sim::systems::Physics' filename='gz-sim-physics-system'/>
    <plugin name='gz::sim::systems::UserCommands' filename='gz-sim-user-
    commands-system'/>
    <plugin name='gz::sim::systems::SceneBroadcaster' filename='gz-sim-scene-
    broadcaster-system'/>
    <plugin name='gz::sim::systems::Contact' filename='gz-sim-contact-system'/>
    <plugin name='gz::sim::systems::Imu' filename='gz-sim-imu-system'/>
    <plugin name='gz::sim::systems::Sensors' filename='gz-sim-sensors-system'>
      <render_engine>ogre2</render_engine>
    </plugin>
    注意：属性必须用单引号（name='...' 而非 name="..."），这是 Gazebo 8 的解析要
    求。插入位置在 </physics> 之后。

  ### 4. SDF 生成脚本 (scripts/generate_sdf.py)

  - 流程：xacro → 临时 URDF → gz sdf -p → SDF
  - 自动将 model 层级的 sensor 移入 base_footprint link 内部
  - 安装在 lib/fishbot_description/generate_sdf.py

  ### 5. Launch 文件 (launch/gazebo_sim.launch.py)

  - 启动流程：generate_sdf.py → SDF 文件 → spawn by file → 等 Gazebo 就绪 → 加载
    controllers

  - gz_args 是字符串 '-r ' + world_path（不能传列表，会导致 -r 和路径黏连）
  - 控制器加载用 controller_manager spawner，不是 ros2 control load_controller
  - 加了 twist_stamper.py 节点（Twist → TwistStamped）
  - 加了 3 条 static TF：laser_link→fishbot/base_footprint/laserscan、
    camera_optical_link→fishbot/base_footprint/rgbd_camera、imu_link→fishbot/
    base_footprint/imu_sensor

  - 模型路径兼容：同时检查 ~/.gz/models 和 ~/.gazebo/models

  ### 6. Bridge 配置 (config/ros_gz_bridge.yaml)

  - 时钟：/clock (GZ_TO_ROS)
  - 激光：/laser_scan → /scan
  - 控制：/cmd_vel (ROS_TO_GZ)
  - IMU：/imu (GZ_TO_ROS)
  - 深度相机路径已更新为 base_footprint（非 camera_link，因为 SDF 中传感器合并进
    了 base_footprint）

  - 彩色图路径：.../rgbd_camera/image
  - 深度图路径：.../rgbd_camera/depth_image
  - 相机信息：.../rgbd_camera/camera_info
  - 点云：.../rgbd_camera/points → /camera/depth/points（PointCloudPacked）
  - 已移除：joint_states 桥接（由 ros2_control 的 joint_state_broadcaster 直接发
    布到 ROS）

  ### 7. 控制器配置 (config/fishbot_ros2_controller.yaml)

  - controller_manager.use_sim_time: true
  - fishbot_joint_state_broadcaster：类型 joint_state_broadcaster/
    JointStateBroadcaster（不加 use_sim_time，继承 CM 级别）

  - fishbot_diff_drive_controller：左轮 left_wheel_joint，右轮
    right_wheel_joint，轮距 0.20m，轮半径 0.032m

  - fishbot_effort_controller：在配置中存在但不被 spawn

  ### 8. package.xml 依赖补全

  添加了：robot_state_publisher, xacro, ros_gz_sim, ros_gz_bridge,
  gz_ros2_control, ros2_controllers, diff_drive_controller,
  joint_state_broadcaster, joint_state_publisher, rviz2, tf2_ros

  ### 9. CMakeLists.txt

  - install(PROGRAMS scripts/twist_stamper.py scripts/generate_sdf.py ...)
  - install(DIRECTORY launch urdf config world ...)（config/gz_server 子目录自动
    包含）

  ### 10. 其他修复

  - rviz 配置文件重命名：dispal_y_model.rviz → display_model.rviz（修复拼写错
    误，与 display_robot.launch.py 中的引用一致）

  ## 当前完整文件清单

   文件                               作用
  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
   src/fishbot_description/launch/    主仿真 launch
   gazebo_sim.launch.py
  ─────────────────────────────────  ───────────────────────────────────────────
   src/fishbot_description/launch/    仅 Rviz2 可视化（不用 Gazebo）
   display_robot.launch.py
  ─────────────────────────────────  ───────────────────────────────────────────
   src/fishbot_description/           Twist→TwistStamped 转换
   scripts/twist_stamper.py
  ─────────────────────────────────  ───────────────────────────────────────────
   src/fishbot_description/           URDF→SDF 转换+传感器修正
   scripts/generate_sdf.py
  ─────────────────────────────────  ───────────────────────────────────────────
   src/fishbot_description/config/    Bridge 话题映射
   ros_gz_bridge.yaml
  ─────────────────────────────────  ───────────────────────────────────────────
   src/fishbot_description/config/    Controller 参数
   fishbot_ros2_controller.yaml
  ─────────────────────────────────  ───────────────────────────────────────────
   src/fishbot_description/config/    已废弃（不再使用 server config 方式加载）
   gz_server/sensors.config
  ─────────────────────────────────  ───────────────────────────────────────────
   src/fishbot_description/world/     仿真世界
   custom_room.world
  ─────────────────────────────────  ───────────────────────────────────────────
   src/fishbot_description/urdf/      主 URDF
   fishbot/fishbot.urdf.xacro
  ─────────────────────────────────  ───────────────────────────────────────────
   src/fishbot_description/urdf/      ros2_control 硬件接口+Gazebo plugin
   fishbot/
   fishbot.ros2_control.xacro
  ─────────────────────────────────  ───────────────────────────────────────────
   src/fishbot_description/urdf/      传感器 SDF 定义
   fishbot/plugins/
   gazebo_sensor_plugin.xacro
  ─────────────────────────────────  ───────────────────────────────────────────
   src/fishbot_description/urdf/      Classic 差速驱动（已不再引用，仅保留）
   fishbot/plugins/
   gazebo_control_plugin.xacro
  ─────────────────────────────────  ───────────────────────────────────────────
   src/fishbot_description/urdf/      底座
   fishbot/base.urdf.xacro
  ─────────────────────────────────  ───────────────────────────────────────────
   src/fishbot_description/urdf/      惯性计算公式
   fishbot/common_inertia.xacro
  ─────────────────────────────────  ───────────────────────────────────────────
   src/fishbot_description/urdf/      IMU/激光/相机 link 定义
   fishbot/sensor/*.urdf.xacro
  ─────────────────────────────────  ───────────────────────────────────────────
   src/fishbot_description/urdf/      轮子和万向轮
   fishbot/actuator/*.urdf.xacro

  ## 不能随意改动的内容

  1. custom_room.world 的系统插件块——属性必须用单引号，Sensors 必须有
     <render_engine>ogre2</render_engine>

  2. gz_args 必须是字符串——不能传 Python 列表
  3. 传感器 reference 保持原型——用 laser_link/imu_link/camera_link 而不是
     base_footprint。URDF→SDF 转换会自动合并 fixed joint 的 link，脚本
     generate_sdf.py 负责将传感器移入 base_footprint

  4. gazebo_control_plugin.xacro 保持不引用——已在 fishbot.urdf.xacro 中注释掉，
     差速控制由 ros2_control 承担

  5. type="gpu_lidar" 不要改回 type="ray"——Harmonic 不支持 CPU ray
  6. type="rgbd_camera" 不要改回 type="depth_camera" 或 type="depth"——只有
     rgbd_camera 同时出彩色图和深度图

  7. 不要重新引入 joint_states 桥接——ros2_control 的 broadcaster 直接发布到 ROS

  ## 已验证可用的仿真功能

  启动命令：

  source /home/qgq/ros2bookcode/chapt6/chapt6_ws/install/setup.bash
  ros2 launch fishbot_description gazebo_sim.launch.py

   传感器    ROS 话题                   频率       验证方式
  ━━━━━━━━  ━━━━━━━━━━━━━━━━━━━━━━━━━  ━━━━━━━━━  ━━━━━━━━━━━━━━━━━━━━━━━━━━
   激光      /scan                      ~4 Hz      Rviz2 LaserScan 可见
  ────────  ─────────────────────────  ─────────  ──────────────────────────
   IMU       /imu                       ~100 Hz    ros2 topic echo /imu
  ────────  ─────────────────────────  ─────────  ──────────────────────────
   深度图    /camera/depth/image_raw    ~5 Hz      rqt_image_view
  ────────  ─────────────────────────  ─────────  ──────────────────────────
   彩色图    /camera/color/image_raw    ~5 Hz      rqt_image_view
  ────────  ─────────────────────────  ─────────  ──────────────────────────
   点云      /camera/depth/points       ~4 Hz      Rviz2 PointCloud2
  ────────  ─────────────────────────  ─────────  ──────────────────────────
   里程计    /odom                      ~50 Hz     Rviz2 或 ros2 topic echo
  ────────  ─────────────────────────  ─────────  ──────────────────────────
   控制      /cmd_vel                   —          teleop_twist_keyboard

  ## 尚存的非关键问题

  1. 材质贴图缺失：Wood_Floor_Dark.jpg 和 Maple.jpg 找不到——纯视觉问题，不影响功
     能

  2. static_transform_publisher 弃用警告：Old-style arguments are deprecated——功
     能正常，不影响

  3. controller_manager remapping 弃用警告：The use of remapping arguments to
     the controller_manager node is deprecated——功能正常

  ## 下一步：导航功能

  用户的下一步是学习 ROS 2 Navigation2。需要在当前仿真基础上搭建导航栈，包括：

  1. 建图（SLAM）：slam_toolbox —— 需要 /scan、/imu、/odom、/tf
  2. 定位（Localization）：nav2_amcl —— 需要地图和上述话题
  3. 路径规划：nav2_planner、nav2_controller —— 需要 /cmd_vel
  4. 可能需要的额外配置：
      - 保存地图为 .pgm + .yaml 格式
      - 创建 nav2_params.yaml 参数文件
      - 创建导航 launch 文件，包含 map_server、amcl、planner_server、
        controller_server、behavior_server、bt_navigator

      - Rviz2 导航面板配置

  当前代码包 fishbot_description 中没有导航相关的配置或 launch 文件——这是接下来
  要添加的内容。
