# 从 Blender 到 VRChat PC

## 先选路线

- 已有 Unity 项目优先沿用其材质、骨架映射、FX、菜单和捕捉方案。在新的资产目录或干净测试项目中操作。保留原 Prefab 与 Blueprint ID，检查导入差异后再决定如何合并。
- 随附生成器面向 Windows PC、Built-in 渲染管线、Humanoid、单张正方形不透明彩色图集、每个蒙皮网格一个子网格、单个带 15 口型的脸网格、专用描边权重组。编辑器代码参考 Avatars SDK 3.10.7 接口。用实际 SDK 重新编译。自定义 Shader 仅用于这条 PC 路径。
- 多材质、透明头发、多脸网格、自定义眼动、非人形、移动端或依赖专用插件时，先用结构检查工具，在 Unity 方式中保留分材质和原控制器，按平台分别重建绑定、材质和物理。不要为适配模板删掉功能或将 PC 版称为 Quest 版。核实当前[创建流程](https://creators.vrchat.com/avatars/creating-your-first-avatar/)、[骨架要求](https://creators.vrchat.com/avatars/rig-requirements/)、[面捕](https://creators.vrchat.com/avatars/face-tracking/)和[平台预算](https://creators.vrchat.com/avatars/avatar-performance-ranking-system/)。

## 准备真实项目配置

从 `assets/snow.json` 复制出 `avatar.json`，使用实际骨名、网格对象名、目标设备及贴图数据逐项校准。示例工程可直接以该示例配置复测。保存 UTF-8。

| 字段 | 取值与核对 |
|---|---|
| id | 字母开头，2–48 位英文字母、数字或下划线。不同角色或并存版本选不同 ID，避免路径和 GUID 冲突。 |
| bones | 键为 Unity HumanTrait 去空格后的名称，值为 FBX 骨名。按层级核对躯干、左右四肢、手指近中远节。不存在的可选骨移除。不要把尾巴指派为人形骨。 |
| view / head_y | Unity 角色局部坐标，米。前者是双眼之间略靠前的视点 [x,y,z]，后者是中性 T 姿头骨关节离地高度，用于检查导入比例。避免把耳尖、发顶或眼高当头骨高度。 |
| stand_from_pose | 已有正常站姿、T 姿静置骨架单位为米、角色面向 Blender −Y 且 +Z 朝上时首选 true。保持源文件当前帧，stand_left 留空数组。取双臂和手掌六骨相对静置姿势的旋转，保留手腕扭转和左右差异。 |
| stand_left | 仅在 stand_from_pose 为 false 时可填角色左侧上臂、前臂、手掌在 Unity 根坐标中的三个目标方向向量，右侧镜像 X。要求两侧有中指近节，只能近似估计，单方向无法决定手腕扭转。留空数组保留导入姿势，随后手工设定展示姿势。 |
| face_mesh / visemes | 填脸对象名与 15 个实际形态键名，依次对应 sil、PP、FF、TH、DD、kk、CH、SS、nn、RR、aa、E、ih、oh、ou。命名可自定义，顺序不可乱。 |
| arkit52 / required_shapes / allow_static | 仅完整 52 通道项目开 arkit52。其余必需键写入 required_shapes。允许零位移的中性键逐项放行，其余静态键要排查。 |
| face_tracking / tracking_overrides | 布尔开关。开启时使用 SDK 的 Face Tracking 集合，按名称近似映射，覆盖表键为当前 SDK 枚举名、值为真实形态键名，空串表示有意禁用。关闭时只配普通 15 口型，覆盖表留空。 |
| atlas_size / padding | 分别填方形 PNG 边长与每侧实际扩边像素。生成器支持 512 到 8192 的二次幂。 |
| single_atlas / ink_group / omit_modifiers | 单图集模板填 true 和线宽顶点组名，组值 0 到 1，输出到 Ink 顶点色红通道。仅列明确定可从导出副本移除的修改器，如由 Shader 代替的描边。已有顶点色需先定通道合并方案。 |

保留正常站姿的源文件。导出副本使用 T 姿 Rest 骨架，确认髋、肩、肘、膝、眼和手指轴向。把驱动、控制器、约束与需烘焙的内容分离，清理活动 Action、NLA、辅助对象和非中性形态值。不要直接应用会丢失形态键的修改器。逐个查看物体的变形骨、非变形组和实际材质槽。确认网格使用同一张贴图，外部 PNG 与打包内容字节一致。导出脚本会重置所选骨架的姿态并清空临时场景以回读，因此只在新后台进程运行。

## 保留多通道顶点色

- 先查清线宽、遮蔽和漫反射各自使用的通道。普通线宽组沿用默认转换，严禁将已有 RGB 蒙版转成同值灰阶。对仅有一个名为 Ink 的线性 POINT / FLOAT_COLOR 属性的项目，在下方 avatar_check.py 命令加 `--preserve-ink`，保留原来的专用线宽组配置。导出时以现有 Ink 为准，不从组重绘。需保留活动颜色属性和材质语义。
- 源与 FBX 同时按线性色值读取，导出报告的 `ink_corner_error` 逐网格列出面角 RGBA 最大绝对误差。要求角顺序相符、值有限且位于 0 到 1、误差不超过 0.00001。另查每个网格 `ink_range`，例如需要变化的躯干阴影通道不能意外退化成常数。多个颜色层或不同排列先给项目建立映射，不得清空原色层绕过检查。
- 确认 R 为描边宽度、G 为局部光照可见度、B 为漫反射起伏时，在 prepare_unity.py 命令加 `--layered-ink`。生成器核对顶点色回读记录后采用 LayeredCel.shader.in。适用于 PC 不透明单图集，用八点对称采样平滑内部纹样，按图集尺寸和实际最窄扩边校准滤波范围。几何边缘检查相机采样。默认材质仅使用红通道描边。
- 已有工程另有动态生成器、双眼模式切换、碰撞及自定义面捕时，保留项目原有编辑器与材质的对应关系。通用打包脚本不会替项目配置专用物理组件。逐文件比对两种归档内的 FBX、图集、Shader、生成代码和 .meta，勿用通用模板覆盖现成完整版。模板编译与 Unity 场景试穿分开记录。

### 站姿校验

对采用 stand_from_pose 的导出，脚本在回读后按父骨到子骨的顺序重放六个四元数，计算全部关节、变形后的顶点、形态键位移和 UV 与源模型之间的最大误差。结果在报告的 pose_frame、stand_rotations 与 blender_replay。此路径要求面序、顶点顺序和坐标系可直接比较，关闭非骨架修改器后只比较基础蒙皮。几何误差超过 0.1 毫米或 UV 坐标误差超过 0.00001 时会报错。先检查单位、转轴、父链、索引、形态键及漏掉的动作骨。

如果确认姿势还包含肩带、躯干、双腿、尾部或手指的主动变化，扩展捕获和 Unity 重放到这些骨骼，或把完整站姿单独烘焙并在 Unity 验证。不要把六骨方式套到全身动作上。保留 T 姿作 Humanoid 参考。四元数回读只验证 Blender 端变换，导入后仍需检查 Unity 的重定向。

## 可执行路径

示例为 PowerShell。先设置 `$skill` 为 SKILL.md 所在目录，`$job` 为项目目录，`$bl` 为 Blender 可执行文件，`$py` 为 Python 3.10+ 可执行文件。输出文件或包目录必须是新路径。使用其他系统时按同样参数调用可执行文件。

~~~powershell
$cfg = Join-Path $job 'avatar.json'
$tex = Join-Path $job 'Paint.png'
& $bl -b "$job/PC.blend" --python-exit-code 1 -P "$skill/scripts/avatar_check.py" -- --profile $cfg --packed --atlas $tex --budget 70000 --export "$job/PC.fbx" --report "$job/pc.json"
if ($LASTEXITCODE -ne 0) { throw 'Read pc.json and repair the source copy first' }
& $py "$skill/scripts/prepare_unity.py" --profile $cfg --fbx "$job/PC.fbx" --atlas $tex --report "$job/pc.json" --out "$job/ImportKit"
if ($LASTEXITCODE -ne 0) { throw 'Inspect the configuration and file hashes' }
~~~

- 示例 70000 是该次 PC 版制作预算。新项目按实测设备与目标等级选预算。多个对象可指定 `--rig RigName --mesh Body --mesh Face`，每个蒙皮件都要列出，包括衣装。脚本不携带静态附件和其他对象，需另行处理并核对完整性。
- 只查源时去掉 `--export`，只查现成 FBX 用 `& $bl -b --factory-startup --python-exit-code 1 -P "$skill/scripts/avatar_check.py" -- --fbx "$job/PC.fbx" --report "$job/readback.json"`。可选 `--profile`。检查范围为网格数据层，修改器生成的几何需在副本单独评估。单独回读不生成可打包凭据。
- 检查网格、三角面、UV 存在和数值、骨骼父链、每点最多四个变形权重、权重和、形态键名和非零幅度。查看 errors、warnings、网格记录、未配对项和图像摘要。回读比较不保证形变方向正确。未通过时保留诊断，修复后换输出文件名复测。资源包仅接受同一份配置、FBX、PNG 和成功的双向检查报告。
- `assets/Avatar.cs.in`、`Cel.shader.in`、`importers.json` 同步生成 Assets 目录、可解压的 -Assets.zip 和 .unitypackage。选择其中一种导入，避免重复。生成器验证归档条目和内容，Prefab 由 Unity 菜单创建。

## Unity 与设备验收

1. 在匹配目标 SDK 的 VRChat Avatars 项目导入包，等待编译。运行 `Tools/<id>/Build PC Avatar`。检查 Generated 中的 Prefab 和材质。确认 Humanoid 有效且 Rig → Configure 的 T 姿、手指和骨链正确。编辑器菜单创建场景实例，不会上传。失败时先看 Console，修正配置后再出包。
2. 检查朝向、脚底、头高、双眼视点、手腕扭转和模型包围盒。站姿仅调整实例手臂，运行时 Animator 或追踪可能接管。需要固定待机时在项目副本配置兼容的待机动画并复测，不要覆盖玩家的身体跟踪。
3. 看未映射和多对一警告。按当前 SDK 的 Unified Expressions 语义逐项校准，复核 useAllTrackingKeys 的输入覆盖。试左右闭眼、上下视线、眉、笑、鼓腮、闭唇、张嘴、舌和全部口型。检查断开输入时语音接管，避免眼睑、注视或下颌重复驱动。只有形态键或 CSV 演示时标明实际设备还未验收。
4. 按需要另配耳尾、衣摆的 PhysBones、碰撞体、换装、表情菜单、参数和 FX。模板不自动生成这些组件。检查急转、屈膝、握拳、抬手摸脸、低头和第一人称穿插。
5. 查看 SDK 实际统计和日志，包括总三角面、材质、骨数、纹理内存、物理、包大小。检查降级材质、近远闪边与双眼显示。运行 VRChat SDK → Builder → Build & Test，分别记录桌面、头显、全身和面捕设备的实测范围。不具备 Unity 时交付导入资源与明确待验项。

## 导入无反应与眼动预览

1. 将生成目录中的 -Assets.zip 解压，合并到含 Assets、Packages、ProjectSettings 的项目根目录。避免 Assets/Assets。或用 Assets → Import Package → Custom Package 选 .unitypackage。两种格式的每项内容与 .meta 都经过比对。复用旧项目时先检查目录和 GUID 冲突。
2. 等 Unity 编译结束。缺少菜单时先看 Console 第一条红错，确认 SDK 版本、Editor 目录和项目类型。在 Tools → 配置 ID → Build PC Avatar 创建实例，旧预制体不会自行更新。
3. 启用 linked_gaze 后可在场景选中角色根对象，在 Tools → 配置 ID → Preview Linked Gaze 设定强度并点四个方向。窗口会同步脸和两个球体上的同名形态键，关窗、保存场景或退出编辑模式时恢复。这个面板仅检查形态键。
4. 通用模板使用原生 FaceTracking。检查 Face Tracking Meshes 同时包含脸和两眼。采用 BoneRotation 时应校准两侧眼骨的中性、上下、左右本地四元数，并移除重复的视线形态键映射，保留独立眨眼。单一网格方案可省略 eye_meshes 和 pivots。项目不需要联动检查时删除 linked_gaze，并同步修改示例的骨名、required_shapes 和 tracking_overrides。
5. 预览完成后仍须检查 SDK Builder 和客户端 Build & Test。高精度项目可省略示例 --budget。实际三角面数、内存和客户端性能等级分别报告。
