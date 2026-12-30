# VRChat 角色建模与精修

一套从角色设定到 VRChat PC 导入包的中文 Skill。适合已有三视图、Blender 模型或 FBX 的角色项目。随附 13 个脚本、材质和 Unity 编辑器模板，以及一份可替换的 Snow 示例配置。

## R8 分层尾巴、腕踝收口与顶点色

- [分层尾巴与腕踝处理](references/layered-tail.md)从连续底层开始，按截面调整蓬松度，再做交错宽毛簇和连续环纹。移除饰毛时同步排查残留权重和物理引用。
- 在独立 Blender 后台进程用 [check_plume.py](scripts/check_plume.py) 对源文件和 FBX 分别检查直尾的静止中线、镜像顶点、宽度曲线、连续蒙皮和指定废弃名称。仅适用于独立网格、全权重来自一条直链、以骨架局部 X=0 为镜面的尾巴。动态回正需另测。
- 按[多通道顶点色流程](references/vrchat.md#保留多通道顶点色)给导出脚本加 `--preserve-ink`，逐面角比较线性颜色。确认 RGB 分别为描边、光照可见度和漫反射起伏后，打包时可选 `--layered-ink` 使用[八点采样材质](assets/LayeredCel.shader.in)。原有单通道流程仍可用。通用模板不包含角色专用物理配置。

## 眼动回归与跨端交接

按[返工定位与跨端交接](references/production-baseline.md)检查肘腕、掌根与三渲二的投影基线。使用 [check_eye_reports.py](scripts/check_eye_reports.py) 复核已有逐眼四方向测量、联动键终点和 FBX 回读报告。需要分别准备导出报告和逐眼测量，设备面捕另验。

## R7.1 毛发与物理

补充布纹与抗锯齿、毛量与尾尖收束、腕踝去环状毛边、骨链惯性与碰撞。新脚本 [check_dynamics.py](scripts/check_dynamics.py) 可在 Blender 逐根转动指定链，检查网格响应、骨链重叠及归位偏移。[使用说明与测试边界](references/fur-dynamics.md) 包含三维源文件和 Unity 运行时的分步验收方法。

## R5 精修与眼动

新增独立球形眼球检查、球心空物体核验、上下左右双眼联动键、Unity 同步预览和可直接解压的 Assets ZIP。附带手爪、足底肉垫与直尾对称的造型和弯曲检查方法。

- [旧模型合成双眼键与独立眼球配置](references/face.md#双眼联动)
- [掌垫、趾节和尾部](references/model-look.md#爪垫与尾部)
- [导入无反应与眼动预览](references/vrchat.md#导入无反应与眼动预览)

## 开始使用

从 GitHub 选择 **Code → Download ZIP**，解压后保留 [SKILL.md](SKILL.md) 与其同级目录。将包含 SKILL.md 的文件夹命名为 `build-vrchat-avatar`，放入支持本地技能的客户端所读取的技能目录，或在工作区里直接指定这份文件。

示例请求

> 使用 $build-vrchat-avatar 检查我的 Blender 工程。保留已确认的脸型、衣服、左右花纹和站姿，只改善眼睛和毛束的清晰度。给出更新前后的正侧背叠图，再导出 VRChat PC 版并回读检查。

## 按任务选择入口

| 任务 | 文档 | 主要工具 |
|---|---|---|
| 造型、分色、毛束与描边 | [建模与材质](references/model-look.md) | cel_material.py |
| 保形加面、图集、抗锯齿与轮廓比较 | [精修与复测](references/precision.md) | refine_grid.py、atlas_plan.py、compare_masks.py |
| 分层直尾、腕踝、摆动复位 | [造型与拓扑](references/layered-tail.md)和[物理验收](references/fur-dynamics.md) | check_plume.py、check_dynamics.py |
| 骨架、蒙皮和动作 | [骨架与动捕](references/rig-motion.md) | rig_audit.py、fk_take.py |
| 面捕、校准和形态键 | [面部与口型](references/face.md) | face_take.py、[映射示例](assets/face52.json) |
| FBX 回读和 Unity 导入包 | [VRChat 交付步骤](references/vrchat.md) | avatar_check.py、prepare_unity.py |

## 运行条件和范围

- Blender 工具在 5.2 环境验证。独立脚本使用 Python 3.10 及以上版本。曲面细分需要 NumPy，轮廓比较还需要 ImageMagick 7。详见 [Blender 操作示例](references/run.md)。
- 默认 Unity 模板面向 VRChat PC、Humanoid 和单张不透明图集。先将 [snow.json](assets/snow.json) 复制到自己的工程，按实际骨名、网格名、视点、贴图和表情校准。仓库不含角色模型、贴图或 SDK。
- 建议在工作副本上操作。导出检查会在独立的 Blender 后台进程内清空临时场景并回读 FBX。生成导入包后，在 Unity 运行 **Tools → 角色 ID → Build PC Avatar**。
- 已用示例工程验证 FBX 回读、站姿重放、归档内容以及两种口型配置的 C# 编译。实际导入、着色器、客户端和设备表现需要在目标环境执行 **Build & Test**。工具不会自动上传角色。
