# 尽的网易Lib

网易《我的世界》基岩版 ModSDK 的 Python 物理与动态光照库。服务端碰撞、客户端补光可以独立使用，不依赖具体玩法模组。引擎 PhysX 负责积分，脚本在模拟前后处理地形、刚体接触和休眠。运行时代码兼容 Python 2.7，不依赖第三方 Python 包。项目由社区维护，与网易和 Mojang 无隶属关系。

[爆炸场与双体扫掠](docs/blast.md) · [集成实战](docs/integration.md) · [客户端补光示例](examples/client.py) · [光照实测与复测](docs/lighting-benchmark.md) · [服务端示例](examples/server.py) · [测试用例](tests/test_physics.py) · [MIT 许可证](LICENSE)

当前源码版本 **0.4.0**。0.4.0 增加跨端爆炸场、双体扫掠，升级时同步 physics.py 与 sweep.py。原项目 `netease-physics` 更名为 `jin-netease-lib`。从 0.1.0 升级时，将旧 Python 包 `netease_physics` 的导入改为 `jin_netease_lib`，不要同时装入旧版和新版。0.2.0 起包含点光，0.3.0 新增光束和射灯，升级时须同步脚本与着色器。

## 能做什么

| 模块 | 用途 |
| --- | --- |
| `model`、`geometry` | 定义材质、旋转盒和复合形状，用多个盒子保留容器或拱门的开口 |
| `sweep`、`contacts`、`step` | 平移扫掠、旋转限位、先处理下层支撑、碰撞冲量和接地翻转 |
| `rest`、`runtime` | 停放时关闭重力，支撑变化或受到冲量时唤醒，按维度管理每一步 |
| `picking` | 将射线变换到局部空间，返回最近命中实体、交点和法线 |
| [`held_effect`、`tools/held_effects.py`](docs/held-particle.md#多后端手持特效) | 手持 GPU 粒子生成、骨骼绑定、距离补偿、相机投影、手动发射和多后端选择。另见[渲染龙隔离试件](docs/dragon-hand.md) |
| [`held_particle`](docs/held-particle.md) | 将第一人称持物骨骼上的局部点投影到相机前，驱动单个原生粒子发射器 |
| [`held_item`、`held_pose`](docs/held-item.md) | 2D 图标与 3D 附着物、双视角切换、手臂注册、握姿变换和定位器换算 |
| [`mount_camera`](docs/mount-camera.md) | 骑乘相机偏移、跨垂直方向翻转、切视角与离座恢复 |
| `placement` | 保留原命中面，在两个切向方向上尝试避让邻块，供客户端预览和服务端复核共用 |
| `lighting` | 客户端光源、更新和到期回收、日照、波动、重叠限亮 |
| `depth_light` | 深度范围光与体积光参数、后处理阶段管理、ShaderSDK 写入适配 |

## 安装

运行包只含 `jin_netease_lib/` 和许可证，不包含行为包清单、实体资源或启动脚本。若行为包脚本根支持顶层导入，可将发布包解压到该根目录。多个模组共存时，建议放在自己的脚本命名空间内。在源码仓库中用 Python 3.8+ 构建，例如脚本包名是 `my_scripts` 时运行

```sh
python tools/package.py jin-netease-lib.zip --namespace my_scripts
```

将压缩包解压到现有的 `my_scripts/` 下，并把示例的导入前缀改为 `my_scripts.jin_netease_lib`。构建工具会改写内部导入，拒绝覆盖已有压缩包。直接复制源码后只改目录名会留下旧的导入路径。

## 宿主同步工具可复用的 API

在库根目录使用 Python 3。已有同步脚本的项目可直接取得要打包的内容，避免自行拼接导入路径或硬编码后处理阶段数量。

```python
from pathlib import Path
from tools.package import runtime_files
from tools.light_resources import light_bindings, resources

scripts = runtime_files("my_scripts")         # 相对脚本包的路径 → 源码或许可字节
bindings = light_bindings("my_lamp")          # order、stages、material，供比对和锁定
assets = resources(Path("base_pack"), "my_lamp")  # 相对资源包的路径 → 合并后的文件字节
```

这些函数只返回数据。宿主负责记录库提交、检查本地改动和写入目标文件。仅接入物理时只需 `runtime_files`。通用 API 和跨项目缺陷在库中共同维护，具体物品、资源标识、玩法参数和事件映射留给宿主。

## 客户端动态光照

使用 OpenGL 时，除了脚本包还需把片元着色器、材质和八个后处理阶段装入资源包。先选取**目标客户端同版本**已有完整原生后处理定义和材质的资源包作为基底；宿主已有其他后处理时先合并它们。以下命令从基底读取，不修改原文件，输出独立 ZIP：

```sh
python tools/light_resources.py --base path/to/base_pack lights.zip
```

检查生成的 `graphics_settings/post_process.json`、`materials/postprocess.material` 和 `shaders/glsl/jin_depth_light.fragment`，确认保留原生及第三方阶段后合入目标资源包。缺少原生九阶段、同名冲突或输出已存在会中止。多个项目同时使用时，传 `--material my_lamp` 并在代码中传 `Lighting(api, material='my_lamp')`。只使用物理时无需合并光照资源。

```python
from jin_netease_lib.lighting import Lighting, Profile

lights = Lighting(clientApi)
lights.select_backend('OpenGL')
lamp = Profile(radius=3., level=.55, volume=.04, duration=.25, color=0xffb750)
lights.add(lamp, center, camera_position, now_seconds, owner='lantern')
lights.render(camera_position, now_seconds)
```

在渲染帧用同一时间源（秒）刷新中心和相机世界坐标；同一 owner 会更新而非重复创建。短时闪光可省略 owner。光源停止后仍需调用 `render` 完成回收；移除时调用 `stop(owner)`，切换维度或退出时调用 `clear()`。可选 `Daylight`、自发光查询名和合并参数由宿主提供。详见 [Lamp 示例](examples/client.py)。

### 光照 API

创建一次 `Lighting` 和 `Profile`，同一个场景的所有调用者在每帧提交后只调用一次 `render`。不要让两个实例同时写同一套材质阶段。

```python
from jin_netease_lib.lighting import Lighting, Profile

scene = Lighting(clientApi)
scene.select_backend('OpenGL')
lamp = Profile(radius=5., level=.85, volume=.18, duration=.2, color=0xffc788)

def frame(eye, now, center, start, hit, forward):
    scene.add_point(lamp, center, eye, now, owner='lamp')
    if hit is not None and hit != start:
        scene.add_ray(lamp, start, hit, eye, now, width=.12, owner='beam', color=0x80deff)
    else:
        scene.stop('beam')
    scene.add_spot(lamp, start, forward, eye, now, length=12., angle=36., softness=.3, owner='torch')
    scene.render(eye, now)
```

| 接口 | 几何参数（世界坐标，单位格） |
| --- | --- |
| `add_point`（原 `add`） | 中心及 Profile 半径，按场景基础半径缩放 |
| `add_ray` | 起点到终点的有限光束，`width` 是直径，默认 0.1 |
| `add_spot` | 顶点、非零方向、轴向长度及完整锥角（度，0 到 180 之间，不含端点），方向自动归一化 |

光束和射灯使用显式尺寸，不随基础点光半径缩放。`softness` 在 0 到 1 之间，表示边缘渐变占半径的比例；设为 0 接近硬边。三种形状共用亮度、体积散射、颜色、寿命和 owner，可用同一 owner 换形。默认 8 个槽，`quality(2)` 为 16，`quality(0)` 关闭。每两盏点光或每根光束、每盏射灯占一个全屏阶段（两个槽），混合后按预算保留高优先级光源。

只改变本地画面，不放置光源方块或写入世界亮度。表面和体积散射使用相机深度裁剪，不等于从灯具发射的碰撞射线，也不生成阴影贴图。需要光束遇墙终止时由宿主提供首个命中点 `hit`，射灯则按命中距离限制 `length`。单层深度不能表示多层透光或完整阴影。

### 像素光与连续光

未启用像素化时使用连续光。调用 `scene.set_pixel_grid()` 或创建 `PixelGrid()` 时，默认对齐世界网格，每格 32 像素。以下配置任选一行，不要每帧重复设置。更改场景设置后，下一帧生效。

```python
scene.set_pixel_grid(32, sizing='per_block', anchor='world', smooth=False)
scene.set_pixel_grid(16, sizing='fixed', anchor='light', smooth=True)
scene.set_pixel_grid(0)
```

- **密度**：`per_block` 每格固定像素数；`fixed` 在光源的参考尺寸上固定像素数。参考尺寸为点光直径、光束长度或射灯锥底直径。16 像素下，点光直径由 2 格变为 4 格，前者横向从 32 变为 64 像素，后者仍为 16 像素。可选 2、4、8、16、32、64、128。
- **对齐**：`world` 从世界原点排列，光移动时格子不动；`light` 从光源位置排列，格子跟着光源移动。两者沿世界坐标轴排列。与方块纹理对齐建议选 `per_block` 和 `world`。
- **平滑**：`smooth=False` 保留硬边；`True` 只在格子边界做平滑过渡。不会模糊场景颜色。像素化仅影响表面受光，体积光视线和深度遮挡保持连续，不降低屏幕渲染分辨率。
- **单灯覆盖**：从 `jin_netease_lib.lighting` 导入 `PixelGrid`，构造 `Profile` 时传入 `grid=PixelGrid(16, 'per_block', 'world', True)`。不传则使用场景设置，改变参数请替换整个配置对象。脚本和着色器必须同步升级。

像素模式复用第三向量的散射通道，用 24 位整数存储模式、分辨率、散射与世界对齐偏移。世界模式的光源位置精度为 1/16 个光照像素，散射强度使用 6 位平方根编码。关闭像素模式时使用原始浮点参数。

**RenderDragon 不要挂载上述 OpenGL 专用后处理资源。** 3.11 开发客户端实测：缺少对应编译材质时，即使不启用灯光也可能在加载阶段触发原生断言。运行时切换库后端不能替代资源包隔离。详见[实机与编译器对照](docs/renderdragon-verification.md)。

启动渲染龙测试前，用 `python tools/dragon_light/check_pack.py pack_dir other_pack_dir --material my_lamp` 逐包检查。把参数换成实际挂载的资源包根目录；默认检查 `jin_depth_light`，自定义材质可重复传入 `--material`。工具只读检查阶段声明、渲染顺序和各个 Pass 的材质引用，发现冲突会以非零状态退出。通过检查不代表渲染龙材质已经编译或生效。

`python tools/dragon_light/build.py --sdk 3.10` 或 `--sdk 3.11` 只生成渲染龙源码工程，**不包含可以直接运行的编译材质或游戏写入端**。宿主可用 `Lighting(api, dragon_writer=writer)` 注入写入端，`select_backend('RenderDragon', sdk_version='3.11')` 切换；写入端接收材质名元组和变动属性字典，全部成功时返回真。不提供写入端时不会启用范围光。

## 物理最小接入

例子假设项目已有服务端系统、可用的实体 ID 和正确配置的实体资源。先用单个无 AI 的自定义物体测试，再启用堆叠。使用命名空间安装时对下列导入做相同调整。

```python
import mod.server.extraServerApi as api
from jin_netease_lib.model import Policy, Shape
from jin_netease_lib.runtime import Physics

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
from jin_netease_lib.picking import ray_parts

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

可选 GPU 检查：使用安装了 ModernGL 的 Python 3 运行 `tools/check_depth_light.py` 和 `tools/dragon_light/check_gpu.py`。它们在离线环境核验数学和参数，不代表游戏已加载。

第一组可用 Python 2.7 或 3 运行，采用本地模拟组件。第二组在 Python 3 下验证两种导入布局和压缩包边界。发布前还需在目标游戏版本验证引擎事件、落地与休眠、拆除支撑、旋转命中、世界退出和重新进入。

v0.1.0 的接入项目已在网易开发世界验证双层承托、移除底座后下落和墙角放置坐标。独立入口在已配置的触发器上做过单步检查。其他引擎版本、全新实体资源和第三方模组组合需分别验证。

请在反馈中提供引擎版本、形状尺寸、姿态、步长和最小复现场景，移除账号、令牌与私人存档。修改核心时优先提交能复现问题的测试。分发或修改时请保留 MIT 版权和许可声明。
