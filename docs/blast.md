# 爆炸场与双体扫掠

从 `jin_netease_lib.physics` 导入 `BlastField` 和 `moving_cast`。二者与现有 World 共用一个物理步。完整调用见 [blast.py](../examples/blast.py)。

## 一次爆炸

1. 在服务端完成维度、权限、伤害和实体选择判定。用世界坐标爆心、非负威力和缩放创建一个场。多个目标共享该场，下一次爆炸重新创建。
2. 可选回调 `solid(cell, inward_face)` 接收相邻格和指向爆心的面法线。只在已加载的格子检测坚固面。每个场最多采样四面，近处反射会增加增益。它不执行穿墙伤害判定。
3. 已接入 World 时调用 `field.apply(world, dimension, accept=allowed, spin_scale=.5)`。它跳过其他维度、固定物体、范围外和被拒绝的目标。返回两份实体 ID 列表，分别表示已施加速度变化和角速度写入失败。不要为重试自旋而二次施加冲量。
4. 已有自定义运动循环可直接用 `impulse(center, half, upward)`、`focus(center, half, base)` 和 `spin(velocity)`。center 和 half 是世界 AABB 中心与半尺寸。调用方负责范围过滤。返回线速度增量为格每游戏刻，自旋为度每游戏刻。apply 默认乘 20 转为格每秒，并将自旋转为弧度每秒。宿主使用其他时间步时传入实际频率。不要同时调用两条施力路径。

## 双体查询

`moving_cast(first, second, pivot, travel, turn, other_pivot, other_travel, other_turn)` 接收两组世界坐标碰撞体，各自的世界支点、本步位移和轴角向量。向量长度是弧度。平移用相对位移，旋转按弧长与最薄形状分段，每段做平移扫掠。命中返回本步比例和从第二个物体朝第一个物体的法线，无命中返回 None。单次最多 512 段，极薄物体或高速旋转需要宿主细分物理步。

运行 `python -B -m unittest discover -s tests` 和 `python -B tools/test_package.py`。在引擎内另查真实碰撞层、单位、实际冲量与卸载清理。示例的两只方块相距五格，合计相向移动五格，第一接触比例为 0.8。
