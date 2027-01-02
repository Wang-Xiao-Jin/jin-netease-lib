# 第一人称持物粒子

持续显示的手持效果用 [Effect 与 HandEmitter](#多后端手持特效)。先根据最终资源确定已出生粒子如何运动，再配置发射点和可用渲染路径。只求出膛点或需要独立移动发射器时，见[相机投影接口](#相机投影接口)。

## 以粒子资源决定空间

把最终基岩版粒子 JSON 传给 `Effect.from_particle(document, offset, ...)`，或将整包资源通过 `particle_index(documents)` 提取为可随行为包分发的字典，构造 Effect 时传入 `policies=索引`。索引只保存改变选路的标志。修改 JSON 后要重建并校验索引，运行时无须读资源包文件。缺少索引的旧调用保守使用原生绑定。位置、旋转、速度继承以 [Bedrock 组件定义](https://learn.microsoft.com/en-us/minecraft/creator/reference/content/particlesreference/particlecomponents/minecraftemitter_local_space?view=minecraft-bedrock-stable) 为准。

- 未声明局部位置时，绑定发射源，已发出的粒子由引擎在世界坐标里模拟。速度继承只影响初速度。选择 GPU 或投影也不能绕过该规则。
- 只跟随平移、继承速度、启用扩展缩放、碰撞、事件、瞬发和单次生命周期都交给原生粒子。只启用旋转而不启用局部位置属于无效组合，导入时报错。原生路径保留资源本身，不调用 [SetRelative](https://mc.163.com/dev/mcmanual/mc-dev/mcdocs/1-ModAPI/接口/特效/微软粒子.html#setrelative) 覆盖独立标志。
- 只有局部位置与旋转同时开启，使用持续发射和循环寿命，且不依赖额外物理、事件或曲线，才考虑手持 GPU 或双距离补偿。GPU 还要求宿主提供等效材质。运动或外观无法等效时不要注册该路径。渲染龙 CSS 试件未进入候选列表。
- 手动发射资源使用自身 ID。一次性发射器自然结束后不自动重播，重新触发时调用 select。离手调用 clear 会清理本系统持有的发射器。需要离手后也保留尾迹时，单独发射脱离绑定的世界效果。

## 多后端手持特效

运行时使用 `jin_netease_lib.held_effect`。每种效果一份 Effect 配置，每个活跃火口独立持有一个 HandEmitter。脚本只依赖宿主传入的客户端工厂、粒子组件、相机和可选的射线查询。模块不主动注册事件。每个火口都要注册独立的 query，初始值为 0。

```python
from jin_netease_lib import held_effect as fx

verified_ids = set()  # Add IDs only after checking the final resource against the implementation.
policies = fx.particle_index(documents, mapped=verified_ids)
spec = fx.Effect('demo:flame', offset, rotation, policies=policies, gpu='query.mod.demo_gpu',
                 flight=fx.Flight('variable.demo_depth', eye_y, hand_scale),
                 manual='demo:puff', dynamic='demo:dynamic',
                 projection=(tip_in_model_units, depth, eye_in_model_units, hand_fov))
hand = fx.HandEmitter(spec, particles, factory, player, camera, block_trace)
hand.select(fx.AUTO, gpu_ready=gl_resource_available)
# Call once per tick while equipped.
hand.tick()
# Call during rendering while active. Use monotonically increasing seconds.
hand.draw(now)
# On unequip, loss of visibility, player change or shutdown.
hand.clear()
```

| 选择值 | 用途及依赖 |
| --- | --- |
| auto | 默认按 gpu、adaptive、bound、dynamic 选择已配置的路径。order 可替换顺序 |
| gpu | 需要配置查询名且传入 `gpu_ready=True`。显式指定也受此限制。开关写入成功后仍需核对画面 |
| adaptive | 常规绑定与远档共用局部参数粒子。尺寸和升程都要乘以 1 + 深度变量。eye_y 用格，trace 接受眼睛、单位方向和检测格数。无检测或有遮挡时留在近档 |
| bound | 由引擎绑定玩家骨骼，offset 使用 CreateBindEntityNew 的格坐标，rotation 使用角度 |
| dynamic | 指定另一份原生效果，例如动态速度积分 |
| projected | 按 HeldProjection 的单位投影，可通过 projected_effect 使用单独校准的资源 |
| manual | 手动资源自动启用，其他资源只能显式指定匹配的手动版本。每次 draw 在绑定骨骼调用一次 EmitManually，要求手动发射资源，密度随帧率变化 |
| locator | 只显式启用。传入 locator 开关并生成附着物动画控制器，在目标端确认不会从头顶发射 |
| off | 停止所有路径 |

宿主可按最终资源内容摘要使旧映射在表达式变化时失效。`mapped` 只豁免组件中的表达式检查，无法绕过空间、碰撞、事件和曲线限制。

切换时再次调用 `select`，每次调用都会清掉旧状态，持续持有时只调用 `tick` 和 `draw`。缺少配置或创建失败会向后尝试，active 指示实际选中路径。所有原生创建都失败时下帧重新尝试。投影和绑定的空间换算不同，需要分别标定。着色器编译失败、错误的定位器或客户端不显示某个材质时，由宿主禁用对应能力或明确指定其他路径。不要将补光开关作为游戏实际后端的证明。

## 用 Python 3 生成 GPU 资源

从源仓的 `tools/held_effects.py` 导入构建器。运行时 zip 不包含构建工具。给每个资源包分配唯一材质名和控制器名。宿主将 Profile.geometry 的返回值加入模型列表，将 resources 返回的材质条目合入 materials/entity.material 的 materials 对象，在资源包相对路径写入着色器，保留其他材质。attach 会向 description 添加一条独立绘制路径，返回对应 render_controller 定义。

```python
from tools.held_effects import Profile, attach, point_motion

flame = Profile(15, .5, .048, velocity=(0, .48), offset=(0, -.012),
                start=(1, 1, 0, 1), end=(.5, 0, 0, .1), power=(1, 2, 1, 1))
mesh = flame.geometry(item_model, 'geometry.demo.wick', 'wick')
materials, shaders = flame.resources('demo_wick')
controller = attach(description, 'flame', 'demo_wick', texture,
                    'geometry.demo.wick', 'controller.render.demo.wick',
                    'c.is_first_person && !q.is_in_ui && query.mod.demo_gpu')
sparks = point_motion(document, size=.02, rate=8, scale=.5)
```

每秒 rate 批，每批 batch 颗，最大同时存活数为 ceil(rate × lifetime) × batch，上限 128。用 min_lifetime 指定寿命下限，size 和 end_size 为半宽，spin 为弧度每秒，velocity、spread、acceleration 在手持投影的右上平面，drag 为线性阻力。scale 同步缩放位移与尺寸。颜色按 end 到 start 和剩余寿命的分通道 power 插值。additive 启用加法混合。独立运动仍跟随当前手部，不会留在场景中。持续发射按全局时间预热，不负责一次性定时事件。

point_motion 只提取局部位置和旋转同时开启且无速度继承、缩放的原生点发射器的运动参数，支持常量和 math.random 的数值范围、XYZ 发射方向、速度、寿命、平面重力、线性阻力。将三维方向归一化后取 XY。瞬发资源必须显式给出重复频率。尺寸、颜色、纹理、朝向与事件由宿主配置，不执行任意 MoLang。碰撞、场景残留和单次爆发优先保留原生资源。用 HeldProjection.point 取得一次性起点后由世界发射器接管。

## 倾斜火焰

给 Profile 指定 plume=True。给 Effect.plume 传四个独立的查询名并在宿主注册，依次为空间方向 XYZ 和点火秒数。Flight 提供眼高与手部缩放标定。把 profile.plume_scale(queries) 写进手持模型的种子骨骼 scale，枢轴必须在火口，父级使用均匀缩放。X/Z 的长度比编码已生成的批数和方向 X，Y/Z 的长度比编码 YZ 平面角度。每批火星的顶点从同一骨骼矩阵展开，尺寸与方向分别处理。该通道只用于种子骨骼。

每帧一次 Plume.sample 保留上一帧火口和惯性状态。向量从世界空间转入视图空间，火口移动超过两格时重置，切槽和销毁均清空。每颗火星的运动、旋转、缩放、颜色和透明度仍由 GPU 按粒龄求值。窗口返回了数值并不保证材质实际读到，需以静止、横移、急停、快速转头、俯仰和高速飞行的画面对照为准。

## 原生事件、碰撞和 MoLang

NativeEffects 接受完整的 Bedrock 粒子文档。component 写原生组件，collision 配置碰撞和最小触发速度，event 可写原生事件树，child 支持 emitter、emitter_bound、particle 与 particle_with_velocity。bundle 按根 ID 收集子效果，检查引用、手动发射要求、缺失事件和递归引用，返回按资源 ID 索引的完整文档。每个文档单独写入资源包 particles 目录。需要宿主提供的外部效果通过 external 显式列出。示例见 [particle_events.py](../examples/particle_events.py)。

```python
from tools.held_effects import NativeEffects

graph = NativeEffects([drop, splash])
graph.child('demo:drop', 'hit', 'demo:splash', 'emitter')
graph.collision('demo:drop', 'hit', min_speed=2, expire_on_contact=True, collision_radius=.06)
resources = graph.bundle(['demo:drop'])
```

完整 MoLang 源码和曲线交给目标引擎执行，表达式所在组件、支持的查询和版本仍受 Bedrock 限制。`point_motion` 只提取部分数值，拒绝碰撞、事件与曲线。不要在 Python 解释资源表达式，也不要在 GPU 重复触发一次性事件。

参考 [碰撞定义](https://learn.microsoft.com/en-us/minecraft/creator/reference/content/particlesreference/particlecomponents/minecraftparticle_motion_collision?view=minecraft-bedrock-stable) 与 [粒子事件](https://learn.microsoft.com/en-us/minecraft/creator/reference/content/particlesreference/particleeffectevents?view=minecraft-bedrock-stable)。

## 分路径验收

先确认开发存档实际挂载的资源包 UUID 与版本。启动器列出 Addons 仍可能缺包。若 `Create` 返回 0 并出现 `configured pack not found`，优先核对挂载，再查粒子定义。

| 场景 | 对照与判断 |
| --- | --- |
| 空间 | 同一发射点同时放出局部和世界粒子，横移后分别追踪已出生颗粒。只有局部粒子随手移动，避免用最新一颗的位置推断整团行为 |
| 手持 GPU | 读取 `active`，确认 `emitter`、`far` 都为空。对照静止、横移和急停的画面，区分根部漂移和随粒龄增大的惯性偏移。离手调用 `clear` 后检查开关复位 |
| 原生回退 | 禁用 GPU 可用信号，对照 `choices` 与 `active`。检查近远档在遮挡、加速和急停时的可见性，切换后核实旧句柄释放 |
| 碰撞与子发射器 | 使用 [particle_events.py](../examples/particle_events.py) 生成的三份资源。让 `drop` 和 `control` 从同一高度以相同初速下落。两组都有红色粒子，只有 `drop` 触地后出现青色 `splash`。继续观察扩散、缩小和消散 |
| 渲染龙 | 单独确认实际后端、编译推送和目标物品着色，并用另一物品作阴性对照。3.11.0.499929 的 ItemInHand 试件只通过离线合成，实机没有看到目标着色，无法确认与 OpenGL 等效 |

网易 Windows 3.10.0.503119 的碰撞对照覆盖了示例的事件链、`math.random` 和 `math.max`。其他表达式和子发射类型需在目标版本另测。

## 相机投影接口

### 只取发射起点

用 `HeldProjection(offset, depth, eye_y, hand_fov, bone='rightitem')` 初始化一次。发射时调用 `point(render, camera)`，取得该帧定位器对应的世界坐标，骨骼或视野不可用时返回 `None`。它不创建发射器。宿主可在检查近墙遮挡后用这个点作为本地尾迹起点，后续轨迹仍由世界坐标决定。服务端碰撞和其他玩家的视角继续用实际发射位置。

投影、原生粒子、手持注册和骑乘相机均可独立于补光模块导入。OpenGL 与 RenderDragon 的材质和补光能力需分别验收，切换补光配置不能证明游戏已切换渲染后端。

### 持续移动独立发射器

运行时使用 Python 2.7。示例假设已有客户端组件工厂、相机组件、玩家 ID 和注册好的粒子资源。带命名空间打包时按宿主包名调整导入。

```python
from jin_netease_lib.held_particle import HeldParticle


class HandEffect(object):
    def __init__(self, factory, player, camera, effect, tip, depth, eye_y, hand_fov):
        self.render = factory.CreateActorRender(player)
        self.camera = camera
        self.particle = HeldParticle(factory.CreateParticleSystem(None), effect, tip,
                                     depth, eye_y, hand_fov, bone='rightitem')

    def frame(self, visible):
        if visible:
            self.particle.update(self.render, self.camera)
        else:
            self.particle.clear()

    def close(self):
        self.particle.clear()
```

- 在客户端渲染帧事件调用 `frame`。由宿主结合本地玩家、槽位、视角、HUD 和点火状态决定 `visible`。离手、切维度或系统销毁时调用 `close`，玩家变化后重新取得渲染组件。
- 每个同时显示的效果保留一个实例。`update` 返回发射器 ID，无法定位或创建时返回 `None`。失效时重建，`clear` 可重复调用。资源使用持续发射和局部位置、旋转，控制发射频率、贴图、粒子速度和渐隐。移除附着物的同名发射事件，避免在头部多发一份。
- `tip` 是相对所选玩家骨骼枢轴的三元组，单位为模型单位。先把定位器沿父链换到该空间，计入握点、旋转与缩放。直接传入物品几何文件中的定位器坐标，通常会漏掉持物槽变换。
- `depth` 是发射器沿相机前向的正距离，16 个模型单位为一格。`eye_y` 是手持矩阵中的眼高基准，Y 向下。`hand_fov` 是手持层的标定视野角度，世界视野由相机读取。深度改变时同步调整资源尺寸和速度。单张截图不能唯一确定深度。
- `project(matrix, fov)` 返回相机空间的右、上、前偏移，不能投影时返回 `None`。`camera_point(eye, forward, offset, fallback=None)` 将该偏移转换成世界坐标，输入前向须为单位向量。

### 投影验证

在网易 Windows 3.10.0.503119 上，玩家可以查询 `rightitem`，附着物内部子骨骼可能返回空。先把原生持物骨骼作为对照，再查实际资源和矩阵。检查水平、仰视、俯视、近墙、挥臂、换槽和切换视角。仰视时观察全屏，头顶放大的粒子可能在平视时完全离开画面。换皮肤、平台、引擎或握姿要重新确认轴向与投影。
