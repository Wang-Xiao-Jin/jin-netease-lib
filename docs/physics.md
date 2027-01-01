# 网易基岩物理 API 接入与验收

本页覆盖物理模块 A 至 J 版，当前对应提交 `669e7f8`。宿主负责订阅物理步事件、提供可用的实体和清理生命周期。较早的[设计](physics-api-design.md)及[功能清单](physics-features.md)包含后续计划。运行时以 `world.capabilities()` 返回的可配置项和下列接口为准。

## 最小接入

```python
from jin_netease_lib import physics as px

world = px.World.from_server(serverApi, gravity=scene_gravity)
world.define("crate", px.Box((.625, .9375, .625)), layer="prop")
world.pair("prop", "block", px.A_ONLY)
world.pair("prop", "mob", px.A_ONLY, px.BEGIN | px.END)
world.pair("prop", "player", px.IGNORE)
world.configure(diagnostics=True)

def added(args):
    if args.get("engineTypeStr") != "example:crate":
        return
    entity_id = args["id"]
    if not world.factory.CreateControlAi(entity_id).SetBlockControlAi(False, False):
        raise RuntimeError("Cannot disable mob AI")
    body = world.attach(entity_id, args["dimensionId"], "crate", px.NEW)
    body.configure(query_mask=px.ATTACK | px.USE, contact_torque=True)

# Hook each callback once, on the matching server simulation phase.
def before(args):
    world.before_step(args)

def after(args):
    world.after_step(args)
```

把 `added` 绑定到服务端 `AddEntityServerEvent`。只在该回调中对本项目拥有的自定义实体调用 `NEW`。实体定义需要移除原版 `minecraft:physics` 并关闭 AI。在创建实体返回之后补调会失败。接入已初始化的主体使用 `ADOPT`。

`scene_gravity` 必须与当前维度实际向下加速度的绝对值一致。它用于预测，不修改引擎场景。实机把 32 误填为 20 时三种新形状均陷入约 0.0375 格，匹配后间隙约 0.001 格。宿主不要为接入本库而修改所有实体的全局重力。

使用打包工具指定命名空间后，相应调整导入前缀。尺寸为格，传入完整宽高深。复合盒的 `parts` 每项为局部中心和半尺寸。脚点作为模型原点。每次正式物理步传入引擎的 `dimensionId` 和秒数 `deltaTime`。实体移除时调用 `world.remove(entity_id)`，该方法只解除库的管理和连接。

- `NEW` 创建 PhysX 主体及触发盒。创建部分失败时由宿主回收该实体。`ADOPT` 接入宿主已准备的主体，调用方负责核对几何、质量和唯一写入权。不要让两套调度器同时更新同一实体。
- `body.apply_impulse(impulse, point)` 接收世界空间冲量和作用点。`apply_impulse_at_center(impulse)` 用于中心冲击。刚体整体共享平移与自转，局部形变和分块断裂仍属扩展。
- `world.raycast((origin, direction, reach), dimension_id, px.ATTACK)` 按旋转部件筛选。宿主另做方块遮挡、距离及使用权限验证。挥手由宿主在确认命中后执行。
- `joint = world.attach_to_block(body, cell, hit, normal)` 或 `world.connect(body, parent, hit)` 默认固定。限长绳传 `mode=px.ROPE, slack=.15`。用 `joint.configure(False)` 暂停、`joint.configure(True)` 重建、`world.detach_joint(joint)` 永久解除。支撑面失效或端点移除会释放。区块信息暂缺时等待下一步。

## 层、开关与调试

`world.pair(a, b, mode, events=0)` 以形参顺序解释响应方。`A_ONLY` 只有 a 受力，反向查询由库自动换算。`B_ONLY` 只有 b 受力。`BOTH` 双向响应，`SENSOR` 只通知，`IGNORE` 忽略。相同层不能单向。外部层 `block`、`mob`、`player` 不接受脚本反推，方块不产生传感事件。`world.on_contact(callback)` 的参数依次是事件位、第一实体、第二实体。按需组合 `BEGIN | STAY | END`。原版实体的寻路和原生碰撞箱另由宿主控制。

层级从低到高为世界、层、类型、实例。调用 `configure` 排队，下一个有效物理步应用。`reset` 清除这一层的覆盖，`body.explain` 可读回值、来源、版本和排队状态。

```python
world.layer("prop").configure(gravity_enabled=True)
world.kind("crate").configure(restitution=.12)
body.configure(contact_torque=False, lock_rotation=(True, False, True))
body.reset("contact_torque", "lock_rotation")
print(body.explain("contact_torque"))
```

| 接口选项 | 作用与边界 |
| --- | --- |
| `gravity_enabled`, `sleep` | 重力、休眠。关重力保留已有速度 |
| `external_torque`, `contact_torque`, `manifold` | 外力转矩、体间接触转矩、接触面求点。地形平衡单独计算 |
| `lock_translation`, `lock_rotation` | 每轴布尔元组，限制脚本求解后的速度。原生约束仍可能施力 |
| `static_friction`, `dynamic_friction`, `restitution` | 覆盖材质参数，恢复默认用 `reset` |
| `query_mask`, `action_feedback`, `placement_adjust` | 射线位掩码、宿主反馈、库贴面修正。需由宿主接入对应入口 |
| `joint_support`, `fast_sweep` | 低速固定组共用地面支撑、略过零位移平移检测。关闭后保留原生连接和转动扫掠 |
| `diagnostics` | 在世界级启用 `get_statistics()`，记录步数、活跃与停放数量。耗时另用网易 mc_profiler |

固定组取实际地面覆盖到的盒角估算支撑，只在低速、无额外冲击且成员均允许时介入。细窄支点、快速复杂链条与长时间跨区块重载需另测。曲面、软体、介质和破坏的接入边界见下文。

## 2026-12-31 回归记录

| 阶段 | 审查重点 | 实际验证 |
| --- | --- | --- |
| A | 生命周期和配置继承 | 独立 World 在开发世界短暂接管测试主体，检查层关闭重力、实例覆盖及移除 |
| B | 查询、碰撞、事件、反馈职责分离 | 两测试体单向响应与射线掩码、宿主确认后一次 Swing 成功。E 复测四只猪单次同速推动，两条空道、两条有大筒。t=31 时前进方向的位置相对大筒起点均为 +0.0714 格，两个大筒各移动 1.179 格。未覆盖自主寻路和动画画面 |
| C | 接触面的作用点和重力预测时刻 | 首轮发现中心碰撞也转动，修正双方预测时刻后，中心、上偏和下偏第 11 次采样角速度分量为 0、−1.108、+1.108 rad/s |
| D | 墙面间隙、失去支撑、低速侧粘 | 204 次贴墙样本间隙约 0.001007 格。拆墙后释放。单纯固定关节仍有组合起伏，共同支撑使最后 80 次各自脚点极差从约 0.0134、0.0109 降到约 0.000008 格 |
| E | 投影等价、旋转扫掠和包布局 | 80 组投影与复合盒对照，旋转与平移开关对照。Python 2.7、3 各通过 22 项物理测试，打包 4 项通过。开发世界另测公共方块关节开、关、再开、移除，复测单向响应、偏击、贴墙和侧粘 |

性能用网易 MCDK `mc_profiler` 的 `python.cpu`，目标 server，CPU 时钟。沿用烟火开发世界的 18 件道具，额外放 5 件同型大筒，每 4 个逻辑 tick 重设竖轴角速度为 2 rad/s。每版 3 轮，每轮 6 秒。表中每格为该函数本轮包含子调用的累计 CPU 秒数，父子项不可相加。

| 版本 | 物理步数 | Bodies.pre_simulate | Box.radius |
| --- | --- | --- | --- |
| D 88cb7f0 | 120 / 119 / 120 | 2.3281 / 3.2656 / 2.5625 | 0.7656 / 0.9688 / 0.7344 |
| E 68e5c7c | 120 / 120 / 120 | 1.4063 / 1.5313 / 1.5938 | 0.1719 / 0.1719 / 0.1875 |

按三轮累计值中位数，物理步入口减少 40.2%，盒投影减少 77.6%。分析器本身有开销，主机有并行任务。关闭分析器后另用服务端逻辑回调记录 540 个间隔，以连续 3 段各 180 个间隔的分位数中位数对照。D 的 P50、P95、P99 分别为 32.603、48.777、52.171 ms，E 为 31.179、48.493、50.102 ms。该指标包含整个服务端调度，无法从中推断单个物理步的独占时间或客户端 FPS。未覆盖全部拥挤堆叠、连续高速碰撞、长链压力和设备档位。

回退单项优先使用开关。回退完整物理模块时，在接入仓库选择已验证的前一提交，重新打包相同命名空间并检查锁文件。回退新增关节 API 之前需同步回退使用该接口的宿主代码。

## F、G 版扩展

本节对应物理提交 `e49af99`。F 版 `2ad72b8` 引入可选的关节、介质和变形。G 版加入曲面与凸包扫掠、接触轴缓存和调试导出。下列代码按需组合，每个世界只注册一次事件。

### 关节

```python
hinge = world.connect(body, parent, hit, px.HINGE, axis=(0., 1., 0.),
                      limits=(-.7, .7), motor=(.5, 20.), breaking=(800., 50.))
slide = world.connect(carriage, rail, hit2, px.SLIDER, axis=(1., 0., 0.), limits=(-1., 1.))
ball = world.connect(link, base, hit3, px.BALL)
spring = world.connect(weight, beam, hit4, px.SPRING, anchor=beam_point,
                       slack=.8, spring=(80., 6.))
```

铰链限位用弧度，马达元组为目标角速度和最大扭矩，滑轨限位用格，弹簧参数为刚度和阻尼。默认不装马达、限位或断裂阈值。可用 `breaking=(force, torque)` 限制连接，单轴阈值用 -1 关闭。断裂后读 `joint.broken`。更换关节参数时解除旧连接再创建。不同端点的世界锚点分别传 `hit` 和 `anchor`。设置失败时回收该次创建的原生句柄。

### 形状、质量和连续碰撞

```python
world.define("ball", px.Sphere(.3), layer="prop", density=10.)
world.define("capsule", px.Capsule(.25, .5), layer="prop")
world.define("ramp", px.Convex([(-.4,0.,-.4),(.4,0.,-.4),(-.4,0.,.4),
                               (.4,0.,.4),(0.,.6,0.)]), layer="prop")
world.define("heavy_base", px.Box((.6,1.,.6), center=(0.,.28,0.),
                                inertia=(.11,.06,.11)), layer="prop")
```

球参数是半径。胶囊第二个值是两球心间距。凸包接受 4 至 32 个不共面的局部点。原生盒形触发器用于发现主体，库的射线和扫掠使用实际曲面或凸包。外部系统的原生射线仍可命中代理盒。球体、胶囊按实际体积算质量。凸包默认用外包盒估算体积及惯量，复杂形状可覆写局部质心及单位质量惯量对角线。自定义惯量作用在脚本冲量路径，不会重写原生关节的惯量张量。

- `relative_ccd` 收集单步移动超过一格的相向刚体，`angular_ccd` 按弧长细分转动，`contact_cache` 复用上一帧同一体对、同一姿态和尺寸的投影。三者默认打开，可用 `configure` 逐项关闭。关闭扩展后仍保留原有线性扫掠。
- 转动检测有采样上限，刚体对每步最多 96 段，地形最多 128 段。圆角扫掠最多细化 16 次。极薄几何、超高角速度和两个同时高速翻滚的物体仍可能漏检。盒体停放和固定组合的角点支撑暂不应用于曲面及任意凸包。

### 水面、风和阻力

```python
world.policy.medium = lambda body, center: dict(surface=62., flow=(.8,0.,0.), wind=(2.,0.,0.))
body.configure(air_drag=.08, water_drag=3., buoyancy=12.)
body.reset("air_drag", "water_drag", "buoyancy")
```

介质采样由宿主提供。水面为世界坐标 Y，水流、风速为格每秒，阻力是响应速率，浮力参数按流体密度解释，三个系数默认为零。没有水面时按空气计算。当前按各部件竖直投影估计浸没比例，作用于质心，不含波浪或水压转矩。

### 破坏、软体和调试

```python
def break_parts(body, strength, point, normal):
    shape = world.policy.shapes[body.kind]
    pieces = list(px.fragments(body, world.pos(body.actor), shape))
    return host_queue_replacement(body.actor, pieces)

world.policy.fracture = break_parts
body.configure(break_impulse=15.)
mesh = px.SoftBody([(0.,4.,0.),(.5,4.,0.),(1.,4.,0.)],
                   [(0,1),(1,2)], pinned=[0], compliance=.0001, tear=1.4)
world.add_soft(mesh, dimension_id, terrain=True)
mesh.impulse(2, (0.,-3.,0.))
mesh.enabled = False
world.remove_soft(mesh)
```

破坏阈值默认为零，表示关闭。碰撞达到阈值后，每步只派发最强一次，返回 False 允许以后重试。宿主实现示例中的 `host_queue_replacement`，负责生成和回收实体。每个预制部件给出世界中心、半尺寸、姿态、质量、线速度及角速度。单盒不会自动切割。软体采用 XPBD 距离约束，支撑体积时需要加对角线。支持固定节点、暂停、局部冲击、地形投影和断边，断边记录在 `mesh.broken`。宿主负责网格渲染，不含自碰撞、流体求解和软硬体双向耦合。

```python
lines = []
world.policy.debug_draw = px.DebugLines(lambda a, b, tag: lines.append((a,b,tag)))
body.configure(debug_draw=True)
# Clear lines before the step. After the step export a non-empty frame.
if lines:
    svg_text = px.DebugLines.svg(lines)
```

调试默认关闭。使用 `box`、`curve`、`center`、`contact` 和 `normal` 标签区分几何、质心、接触点和法线。回调仅收集当前参与计算的对象。按帧清空，避免长时间保存线段。导出 SVG 字符串或对接宿主的绘制工具，不会自动向玩家展示调试图形。

### F、G 实机审查记录

- F 版逐项创建、关闭、重建、释放铰链、滑轨、球形关节和弹簧。铰链马达和限位设置成功，读取断裂阈值为 1500 N 与 500 N·m。另用极低断裂阈值 (0.1, 0.1) 做实机超载，关节报告 broken，原生句柄和连接记录均被释放。测试介质使用宿主提供的恒定水面和水平流速，软体断边记录为 (0, 1)。
- G 版通过临时实体的 AddEntityServerEvent 接入独立 World。在相同重力下，球、胶囊和四棱锥从地面上方三格释放，采样 43、83、123、163 时均在离地约 0.001 格处。三者各触发一次超过阈值的回调，另测双部件组合从三格高处落下，阈值回调收到冲量 18.432。宿主用 fragments 的结果替换原体，生成两个独立刚体，质量各 0.64，与拆分结果一致，两块均落地停稳。调试帧包含质心和接触法线，SVG 序列化成功。
- 相向碰撞双方初速度大小分别设为 24、48、72 格每秒。三组的中心间距最小值均为 0.625 格，等于模型宽度。三组首步求解后的速度大小均约 23.66 格每秒，已发生提前减速。
- 六层堆叠最后 110 次采样，各层脚点极差小于记录精度 0.00001 格。与 E 版相同的旋转负载下，G 版 mc_profiler 三轮各 120 步，Bodies.pre_simulate 累计 CPU 秒数 1.7188、1.6406、1.7969。新增功能有成本，此处不沿用 E 版的降幅。

## I、J 版的接触预筛选和休眠

I 版 `8ed1cd1` 为候选体对增加 `swept_bounds`，默认开启。用当前几何的世界包围盒、相对平移和绕质心转动时各轴最大位移估计整步覆盖范围。仅排除全程不可能相交的体对，端点接触仍交给精确检测。可对单个物体调用 `configure(swept_bounds=False)` 做对照，`reset("swept_bounds")` 恢复继承。普通实体候选只缓存一个物理步，停放包围盒在重新休眠时重建。

J 版 `669e7f8` 将休眠支撑的检查与射线使用的配置快照分开。选取和诊断设置变化不再普遍唤醒物体。地形或承托物失去支撑资格时仍须唤醒上层。自定义宿主移除物体后，除解除连接和休眠登记外，还需调用该世界的 `policy.settings.forget(body)` 清理实例覆盖及待应用的配置。使用 `World.remove` 已包含这一步。

### 网易内部性能采样

开发世界保留原有 18 件道具，在同一片平地上放 4×3 个大筒，中心间隔 1 格，每四个逻辑 tick 重置竖轴角速度为 2 rad/s。网易 MCDK `mc_profiler` 采集服务端 `python.cpu`，每轮 6 秒。采样器对两版造成的步数损失不同，所以用 `Bodies.pre_simulate` 的累计 CPU 毫秒数除以该轮调用次数。这里的单步值含分析器开销和子调用。

| 版本和样本 | 物理步数 | 每步 CPU 毫秒 |
| --- | --- | --- |
| H，原位 | 44 / 50 / 49 | 94.105 / 92.500 / 89.286 |
| I，出现水平位移 | 72 / 90 / 82 | 52.734 / 45.486 / 48.780 |
| I，原位复测 | 112 / 108 / 115 | 33.761 / 36.748 / 34.239 |
| J，原位复测 | 103 / 104 / 96 | 37.925 / 36.208 / 41.178 |

I 第一组最大水平偏移约 1.222 格，未查明具体原因。原位复测未出现水平偏移，附近检测到普通生物。以 H 为基准，I、J 原位样本的每步 CPU 时间中位数分别减少约 63%、59%。关闭分析器后另记录两段各 180 个逻辑 tick 间隔，H 的 P95 为 95.224、116.034 ms，J 为 52.375、50.958 ms。另测 48 件静置物体，每版单轮 120 步，H 与 I 的累计 CPU 时间分别为 1.1406 和 0.4844 秒。具体设备、附近实体与并行进程都会影响数据，不能据此推算客户端 FPS。


## K 版的密集场景检测

`7e58e2f` 在同一物理步内复用脚点与旋转都相同的碰撞盒。开启 `swept_bounds` 且候选数至少为 8 时，先比较沿 X 和 Z 的运动范围。区间相交仍需检查相对运动并做精确检测。碰撞改变速度后丢弃关联的区间。关闭 `swept_bounds` 可绕过这层筛选。

开启 `fast_sweep` 时，直立单盒竖直下降且最高障碍面覆盖盒底中心，可以直接算接触时刻。只允许绕竖轴转动。初始穿透、倾倒、斜向移动、飞行和边缘悬挑等情况继续做完整检测。旋转轴缓存限于当前物理步。

### 30 个活动体的实机对照

网易 3.11.0.499929 的隔离空白平地，6×5 个大筒，中心间隔 1 格，每 4 个逻辑 tick 设置竖轴角速度 2 rad/s。网易 MCDK `mc_profiler` 在服务端以 `python.cpu`、CPU 时钟采集，每轮 6 秒。单步耗时包含子调用和分析器开销，按每轮 `Bodies.pre_simulate` 的累计 CPU 时间除以调用次数计算。

| 版本 | 三轮物理步数 | 每步 CPU 毫秒 | 中位数 |
| --- | --- | --- | --- |
| J | 30、32、33 | 135.938、135.742、124.527 | 135.742 |
| K | 65、65、65 | 61.779、58.894、60.337 | 60.337 |

该负载下单步中位数降低 55.6%。关闭分析器后另取两段各 180 个服务端调度间隔，J 的 P95 为 129.722、134.260 毫秒，K 为 56.460、61.777 毫秒。J 的间隔中位数不足 1 毫秒，存在集中回调的迹象。这个测量不能换算为客户端帧率。K 版定期抽查时，30 个体均未休眠，水平漂移为 0，高度偏差最大约 0.000001 格。上述结果只覆盖该版本、场景和设备。


## L、M 版支撑与侧翻

L 版 `f67f868` 使用多个底座的接触面确定重心投影是否落在支撑区域内，休眠时记录所有参与支撑的底座。转动投影已检查过的平坦地面可以跳过重复的竖轴扫掠。M 版 `02eaaec` 在承托边缘解算切向速度和转动，避免把悬空角当作支点反复扶正。对同一物理步、同一姿态的包围盒投影做复用，变换姿态后失效。

### 适用范围和开关

- `body.configure(support_polygon=False)` 退回单底座支撑，`body.reset("support_polygon")` 恢复继承。也可在世界或种类作用域配置。设置在下个物理步生效，已休眠的承托物会复核依赖。
- 多底座计算用于单盒和水平盒顶形成的承托面，使用接触点投影的凸包。重心投影在区域外时，按最近的支撑边缘计算转动。曲面、复合碰撞体和非水平底座保留原有路径。
- 此计算依赖 `manifold`、`contact_torque`、重力和可自由转动的刚体。关闭任一前提或锁定旋转轴时，回到原承托路径。不会绕过碰撞层规则。静摩擦按 `static_friction` 阈值判断，超过后按 `dynamic_friction` 减速，两个系数均可设为 0。
- `joint_support` 控制自由固定关节组的地面承托。探测角点遭遇的浅层地面重叠时，允许深至 0.18 格，纠正速度仍受限制。该范围不用于把深埋地下的物体传送到表面。

### 审查和验收

使用两个相距 0.84 格的水平底座，中央上层大筒宽 0.625 格。两组分别移除左、右底座。L 版首次采样可以起转，但第 100 次采样仍在小幅摆动。M 版的离线测试连续积分 10 步，并在网易 3.11.0.499929 上复测。起始时两组都记录了两个底座。移除一个后分别向左右倾倒，第 35、60、100 次采样均保持横躺，最终重新休眠。底部回读为 −60.0000 格。


### 内部性能诊断

每版都使用相同烟火工艺双包、独立平地开发世界和 1 格间隔。30 体用 6×5，50 体用 10×5，100 体用 10×10。每 4 个逻辑 tick 把活动组竖轴角速度设为 2 rad/s，其他体等待休眠。每次开始和结束都回读实际数量、休眠数和位置。使用网易 `mc_profiler` 服务端 `python.cpu`、CPU 时钟，每轮 6 秒。表中数值是 `Bodies.pre_simulate` 累计 CPU 毫秒数除以当轮调用次数，包含分析器及子调用开销。

| 总数 | 活动数 | L 版每步毫秒 | M 版每步毫秒 |
| ---: | ---: | ---: | ---: |
| 30 | 30 | 32.621、32.177、29.806 | 32.218、31.118、30.839 |
| 50 | 0 | 3.646 | 3.776 |
| 50 | 25 | 33.766 | 41.487、36.141、34.292 |
| 50 | 50 | 59.556 | 45.313 |
| 100 | 0 | 4.427 | 4.427 |
| 100 | 50 | 62.500 | 73.623、65.065、73.093 |
| 100 | 100 | 97.569 | 85.000 |

30 体三轮中位数从 K 版的 60.337 毫秒降至 M 版的 31.118 毫秒，下降约 48.4%。其他负载的轮数见表，不把单轮波动解释为稳定增益。
关闭采样器后，100 体全部活动的 180 个连续服务端调度间隔，L 版平均 33.190 毫秒、P95 148.326 毫秒、P99 171.279 毫秒，M 版平均 33.033 毫秒、P95 119.323 毫秒、P99 135.424 毫秒。两版中位数均低于 1 毫秒，可见回调存在明显聚集。不能据此推算渲染帧率。

### N 版的休眠缓存

`09bf273` 在物体成功休眠时保存碰撞形状和范围。处理相邻活动体时，每步先核对形状对象、脚点和四元数，发生变化就重新构造。唤醒后丢弃旧几何。沿用 `contact_cache` 开关，关闭时跳过这些缓存。位置和冲量仍按当步状态计算。

对照组保持 100 个大筒中的 50 个休眠，只切换这 50 个实例的缓存。五轮按开、关、开、关、开排列，单步 CPU 耗时分别为 56.588、63.965、73.698、76.136、71.150 毫秒。查询相同姿态的 50 个休眠体，开启时 50 个复用原碰撞盒，关闭时 0 个。每步 Shape.colliders 调用次数从约 100 降至约 50。单步耗时区间有重叠，未证实稳定的总耗时收益。

最终版在烟火工艺里的同场景复测如下。每项为每步 CPU 毫秒数。

| 总数 | 全休眠 | 半休眠 | 全活动 |
| ---: | ---: | ---: | ---: |
| 30 | 未采集 | 未采集 | 39.299、30.200、30.973 |
| 50 | 2.474 | 31.115 | 57.363 |
| 100 | 4.464 | 56.588、73.698、71.150 | 126.512、119.196、96.875 |

N 版 30 体三轮中位数为 30.973 毫秒，比 K 版低 48.7%。100 体全活动的三轮中位数为 119.196 毫秒，高于 M 版的单轮读数。关闭分析器后再取 180 个间隔，平均 33.219 毫秒，P95 138.057 毫秒，P99 154.583 毫秒。100 体全休眠第一次查询时分析会话失效，表中使用重新初始化后的有效采样。重负载仍有抖动。


## 投掷物触地翻滚

`a47e648` 增加可选的 `rolling_contact`，`7985893` 允许宿主为翻滚时的地面接触单独提供材质。公共库默认关闭。通过 `body.configure(rolling_contact=True)` 启用，通过 `body.reset('rolling_contact')` 恢复继承。关闭接触力矩或锁定任一旋转、平移轴时沿用原接触逻辑。

地面碰撞在本步剩余时间内产生切向减速，绕地面法向与行进方向叉乘得到的轴补充角速度。补偿量受本次速度损失、物体半径、剩余切向速度和最大角速度约束。保留原来的重力力矩、姿态积分、障碍检查及休眠判断。翻滚时允许最低角短暂低于连续地面接缝至多 0.01 格，以免把接缝当作侧墙。高于该容差的台阶仍进入碰撞检测。

这是面向盒状投掷物的近似模型。它没有模拟圆柱外壳的连续曲面，也不强制无滑动。宿主可以用 `Frame.rolling_enabled` 限制生效阶段，用 `Frame.rolling_material` 返回地面动摩擦和回弹系数。墙壁和物体间碰撞继续使用各自的接触逻辑。
