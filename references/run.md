# 在 Blender 5.2 中运行与交付

先另存工作副本，在 Scripting 工作区运行。把根路径替换为本技能 SKILL.md 所在的实际目录。每段示例独立使用，按工程实际名称改写。run_path 只加载函数。四个工具不自动保存 .blend，也不联网。

~~~python
from pathlib import Path
import runpy, bpy, json
base=Path(r"实际技能目录")
def tool(name):
    return runpy.run_path(str(base/"scripts"/(name+".py")))
objects=bpy.data.objects
audit=tool("rig_audit")
print(json.dumps(audit["audit"](budget=4),ensure_ascii=False,indent=2))
~~~

## 先查结构再操作

- 审计按启用的 Armature 修改器与 use_deform 骨名取权重。每类返回总数和最多 12 个示例顶点。跳过项要看是否属于刚性附件、骨包络、多骨架或无绑定。左右命名只看 Left/Right 和 .L/.R，非对称设计需人工判读。零报告不代表变形正常。
- 接触测试先在静止时确定鞋底或爪垫标记的世界位置 p，再用 (rig.matrix_world @ rig.pose.bones[name].matrix).inverted() @ p 求骨局部 offset。无偏移测的是骨头起点。位移单位 BU，换算成米前检查单位设置和已知身高。移动支撑使用无缩放参考对象。

~~~python
arm=objects["Rig"]
print(audit["contact"](arm,"Foot.L",15,28,offset=(0,.08,-.025)))
# 如果要测随平台接触，在调用里加 reference=objects["PlatformFrame"]
~~~

## 生成材质

~~~python
mat=tool("cel_material")["build"]("Cel.Coat.Take01",
    colors=((.065,.05,.16),(.24,.32,.63),(.57,.74,.92)),
    cuts=(.2,.56),target=objects["Coat"])
~~~

颜色为场景线性 RGB，顺序从暗到亮。目标须是未分配材质、无共享数据的网格。不传 target 会返回未指派的材质，需手动指派或保留用户计数。脚本不改渲染器、灯光与色彩管理。重名时报错，先确认已有材质用途。

## 离线面捕

~~~python
face=tool("face_take")
result=face["ingest"](objects["FaceTake"],base/"assets"/"face_demo.csv",
    map_path=base/"assets"/"face52.json",start=1)
print(result)
~~~

- 先复制网格并确认网格和 Key 都独立，基底为相对形态键。测试时需要 eyeBlinkLeft、eyeBlinkRight、jawOpen、mouthSmileLeft、mouthSmileRight。30 fps 下合成样例共 14 行，对应项目帧 1–31，第 4 帧仅左眼闭，第 21–23 帧双闭。第 1 秒后的空白无额外动作。该样例只验证数据链。
- CSV 用 UTF-8、逗号分隔，time_s 为严格递增的秒数。导入器以首样本对齐 start，可含小数帧，支持非整数帧率。先拆分长缺口，默认最大间隔 0.25 秒。不支持乱序、空值、绝对形态键、已有动画/驱动/NLA、多个来源写同一键。目标键需覆盖 0–1。源列少于 52 个可以直接用。仅当明确允许舍弃缺键的输入列时传 allow_partial=True，并检查 skipped。
- 复制模板到项目，用目标 key 名和中性/峰值校准。相机或实时协议先通过已有接收器转为带时间戳的系数。头、躯干、眼骨和键间消冲另行处理。脚本不会从普通视频识别五官或替空网格雕出表情。

## 离线动捕

~~~python
# 只演示一段完整的父子链，实际映射按目标骨名到源骨名填写
pairs={"Root":"Hips","Spine":"Spine","Chest":"Spine1"}
take=tool("fk_take")["retarget"](objects["Source"],objects["CleanFK"],
    pairs,1,90,root="Root",stride=1.05)
print(take)
~~~

- 使用当前场景时间轴。先将 BVH、FBX 或接收器数据校正到项目时间与共用静止姿势。源对象变换必须固定，允许读取已求值的源姿势。目标独立、无父对象、无约束、无驱动或动画、静止姿势、四元数、继承旋转，双方去除缩放、镜像和剪切。只在目标干净副本运行。骨轴 roll 可以不同。映射一一对应，必须覆盖每个所选目标骨的所有祖先，不要将源 Hips 同时映射给 Root 和 Hips。
- root 省略时仅转旋转。指定时必须为映射中的顶层骨，stride 仅缩放该骨相对静止位置的平移。需要独立 Root 和 Hips 分工时，先用匹配结构的中间骨架再分离位移。脚本不求脚锁、不修改源动作、不处理实时流。长片先跑含抬脚和落脚的短段，回中性，确认左右和单位，再对新的干净副本跑全段。

## 平台分支与复验

| 去向 | 操作 | 回读 |
|---|---|---|
| Blender 成片 | 收集贴图或打包资源，保存控制架、源动作、烘焙副本、相机、灯和色彩设置。先出透明或纯色背景的短序列 | 重新打开，检查丢图、闪边、表情峰值、起止帧和重复变换 |
| FBX / Unity | 复制出变形骨架，保留所需附件骨和父链，烘焙后按目标轴与单位导出。检查形态键可用性和是否发生意外网格应用。Humanoid 先对齐必要骨与参考姿势，非人形按 Generic 或自定义链处理 | 新项目比身高、根方向、指向、眨眼、视线、动作循环和衣物。重建卡通材质，单独迁移物理 |
| GLB / VRM | 保留蒙皮、变形目标与动作。按目标插件重建卡通材质、表情预设、视线与弹簧骨。核对版本和授权元数据 | 目标查看器中试每个表情和摆动，检查颜色空间、背面与法线 |
| VRChat / 实时演出 | 查当前 SDK 与设备限制。配置 Avatar Descriptor、视点、眼动、口型槽、表情开关、挂点和碰撞体。明确实时参数如何到达目标，不把 ARKit 键名当成已接入设备 | 本地预览核对嘴型、眨眼冲突、切装、近脸遮挡、快速转头与平台预算。未实际运行时标待验，不擅自发布 |

[VRChat Avatar 入口](https://creators.vrchat.com/avatars/) · [优化建议](https://creators.vrchat.com/avatars/avatar-optimizing-tips/)

交付时记录模型对象、目标版本、每段动作帧率与时间范围、实际映射数、跳过项、峰值偏差、滑步量和已知缺口。
