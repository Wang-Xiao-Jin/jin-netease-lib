# netease-physics

网易《我的世界》基岩版 ModSDK 的脚本刚体库。适合需要堆叠、翻倒、投掷或精确选取的自定义实体。引擎 PhysX 负责积分，脚本在模拟前后处理地形、刚体接触和休眠。运行时代码兼容 Python 2.7，不依赖第三方 Python 包。项目由社区维护，与网易和 Mojang 无隶属关系。

[下载 v0.1.0 运行包](https://github.com/Wang-Xiao-Jin/netease-physics/releases/tag/v0.1.0) · [服务端示例](examples/server.py) · [测试用例](tests/test_physics.py) · [MIT 许可证](LICENSE)

## 能做什么

| 模块 | 用途 |
| --- | --- |
| `model`、`geometry` | 定义材质、旋转盒和复合形状，用多个盒子保留容器或拱门的开口 |
| `sweep`、`contacts`、`step` | 平移扫掠、旋转限位、先处理下层支撑、碰撞冲量和接地翻转 |
| `rest`、`runtime` | 停放时关闭重力，支撑变化或受到冲量时唤醒，按维度管理每一步 |
| `picking` | 将射线变换到局部空间，返回最近命中实体、交点和法线 |
| `placement` | 保留原命中面，在两个切向方向上尝试避让邻块，供客户端预览和服务端复核共用 |

## 安装

运行包只含 `netease_physics/` 和许可证，不包含行为包清单、实体资源或启动脚本。若行为包脚本根支持顶层导入，可将发布包解压到该根目录。多个模组共存时，建议放在自己的脚本命名空间内。在源码仓库中用 Python 3.8+ 构建，例如脚本包名是 `my_scripts` 时运行

```sh
python tools/package.py physics.zip --namespace my_scripts
```

将压缩包解压到现有的 `my_scripts/` 下，并把示例的导入前缀改为 `my_scripts.netease_physics`。构建工具会改写内部导入，拒绝覆盖已有压缩包。直接复制源码后只改目录名会留下旧的导入路径。

## 最小接入

例子假设项目已有服务端系统、可用的实体 ID 和正确配置的实体资源。先用单个无 AI 的自定义物体测试，再启用堆叠。使用命名空间安装时对下列导入做相同调整。

```python
import mod.server.extraServerApi as api
from netease_physics.model import Policy, Shape
from netease_physics.runtime import Physics

# 示例值，需与目标场景向下重力的绝对值一致
policy = Policy({'crate': Shape((0.6, 0.8, 0.6))}, gravity=32.0)
physics = Physics(api.GetEngineCompFactory(), api.GetLevelId(),
                  api.GetMinecraftEnum(), policy)
```

| 宿主时机 | 调用 |
| --- | --- |
| 新实体组件就绪 | 完成 AI 和原生碰撞配置后调用 `physics.add(actor_id, 'crate', dimension)` |
| PhysXPreSimulateServerEvent | `physics.before(args)` |
| PhysXPostSimulateServerEvent | `physics.after(args)` |
| 方块支撑变化 | `physics.rest.changed(dimension, (x, y, z))` |
| 施加速度增量 | `physics.props[actor_id].impulse(physics, (1., 2., 0.))` |
| 实体退出世界 | `physics.removed(actor_id)`，同时按宿主生命周期解绑回调 |

每个世界创建一个实例，按维度成对转发事件。保留原始 `dimensionId` 和 `deltaTime`，不要重复推进同一物理步。只有已经正确配置触发器、质量和质心时才传 `initialize=False`。初始化中断时，宿主负责回收部分创建的对象。`removed` 只清理登记和支撑关系。客户端姿态同步、存档迁移、实体创建销毁和权限校验均由宿主负责。

## 模型约定

- 长度单位为格，时间单位为秒，Y 轴向上。姿态用单位四元数 `(x, y, z, w)`，原点在物体底面中心。
- `Shape(size)` 的 size 是完整长宽高，按 X、Y、Z 排列。`parts` 每项是局部中心与三轴半尺寸。外包尺寸须覆盖所有部件，尽量避免部件重叠，默认质量按各部件体积相加。非对称物体的接地力矩按外包中心近似。
- `material` 依次为接地转动阻力系数、滑动摩擦系数、恢复系数。当前求解器面向小型道具，使用盒体近似和离散旋转检测。超大物件、极高角速度、网格凹面以及多种原生刚体混合时需重新验证。避免让原生实体碰撞和脚本同时对同一接触施加反力。
- `Policy` 可按实例覆盖固定状态、忽略对象、碰撞和休眠回调。宿主可直接使用 `Frame`、`Resting` 接入已有实体系统。采用自有调度时无需重复创建 `Physics` 并推进第二次。

## 射线与贴面放置

```python
from netease_physics.picking import ray_parts

ray = ((0., 0.4, -3.), (0., 0., 1.), 5.)
shape = policy.shapes['crate']
targets = [('demo', (0., 0., 0.), (0., 0., 0., 1.), shape.parts)]
hit = ray_parts(ray, targets)
```

方向须归一化。从形状内部出发的射线跳过该部件。命中时返回 `(actor, point, normal)`，未命中返回 `None`。宿主提供候选对象，并复核方块遮挡、交互距离和玩家权限。

[贴面示例](examples/placement.py) 使用 `fit_face` 保持原始锚点与求解结果分离。用真实方块碰撞边界限制修正范围，目标方块未知时不尝试滑移。视角不动时也要随邻块更新重新求解。客户端发送原始命中，服务端从可信视角独立验证。示例中的实体检查函数由接入方提供。

## 验证与维护

```sh
python -B -m unittest discover -s tests
python -B tools/test_package.py
```

第一组可用 Python 2.7 或 3 运行，采用本地模拟组件。第二组在 Python 3 下验证两种导入布局和压缩包边界。发布前还需在目标游戏版本验证引擎事件、落地与休眠、拆除支撑、旋转命中、世界退出和重新进入。

v0.1.0 的接入项目已在网易开发世界验证双层承托、移除底座后下落和墙角放置坐标。独立入口在已配置的触发器上做过单步检查。其他引擎版本、全新实体资源和第三方模组组合需分别验证。

请在反馈中提供引擎版本、形状尺寸、姿态、步长和最小复现场景，移除账号、令牌与私人存档。修改核心时优先提交能复现问题的测试。分发或修改时请保留 MIT 版权和许可声明。
