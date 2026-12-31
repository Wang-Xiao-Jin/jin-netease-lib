# 网易基岩物理 API 接入与验收

本页对应物理模块提交 `68e5c7c`。宿主负责订阅物理步事件、提供可用的实体和清理生命周期。较早的[设计](physics-api-design.md)及[功能清单](physics-features.md)包含后续计划。运行时以 `world.capabilities()` 返回的可配置项和下列接口为准。

## 最小接入

```python
from jin_netease_lib import physics as px

world = px.World.from_server(serverApi, gravity=20.)
world.define("crate", px.Box((.625, .9375, .625)), layer="prop")
world.pair("prop", "block", px.A_ONLY)
world.pair("prop", "mob", px.A_ONLY, px.BEGIN | px.END)
world.pair("prop", "player", px.IGNORE)
world.configure(diagnostics=True)
body = world.attach(entity_id, dimension_id, "crate", px.NEW)
body.configure(query_mask=px.ATTACK | px.USE, contact_torque=True)

# Hook each callback once, on the matching server simulation phase.
def before(args):
    world.before_step(args)

def after(args):
    world.after_step(args)
```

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

固定组取实际地面覆盖到的盒角估算支撑，只在低速、无额外冲击且成员均允许时介入。细窄支点、快速复杂链条与长时间跨区块重载需另测。球、胶囊、软体、风场、浮力和破坏尚无通用求解接口。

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
