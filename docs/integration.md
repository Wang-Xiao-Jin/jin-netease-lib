# 网易 ModSDK 集成实战

本页配套 [festival.py](../examples/festival.py) 和 [示例测试](../tests/test_festival_example.py)。示例用一个可施力的箱子和一个跟随燃点的灯，演示物理、表现与网络的分工。库不负责注册业务实体或推送网络消息。

## 1. 挂载与版本

在 Python 3 环境从源码根打包。运行时沿用宿主的 ModSDK Python 环境。

```sh
python -B tools/package.py runtime.zip --namespace my_scripts
python -B tools/light_resources.py --base path/to/resource_pack lighting.zip
```

将 runtime.zip 解压到行为包脚本目录 my_scripts，示例导入同步改为 my_scripts.jin_netease_lib。用对应客户端版本的完整资源包作为光照合并基底，检查相同材质名、重复阶段和其他插件的注册顺序后再合并输出。已通过宿主脚本同步时只维护一条来源，并记录脚本、资源和许可的修订号。

## 2. 服务端物理

| 时机 | 宿主操作 | 校验 |
| --- | --- | --- |
| 系统初始化 | `world = px.World.from_server(server_api, gravity)`，随后 `define_crate(world)` | 重力按引擎场景设置传入，单位格每平方秒 |
| 实体可用 | `body = attach_crate(world, actor, dimension)` | NEW 仅用于尚未创建 PxActor 的实体，已有配置正确的触发器用 ADOPT |
| 模拟前和模拟后 | 在各自事件调用一次 `world.before_step(args)`、`world.after_step(args)` | 保留 dimensionId、deltaTime 等原始事件字段，避免多系统重复驱动 |
| 交互 | 在服务端确认权限和距离，再调用 `launch(body)` | 检查布尔返回值，质量无效时不可假设施力成功 |
| 实体卸载 | `world.removed(actor)` | 释放体、关节与休眠关联，实体删除仍由宿主决定 |

`apply_impulse_at_center` 接收冲量，按质量折算速度变化。对偏心碰撞调用 `apply_impulse(impulse, point)`，point 是世界坐标。只需直接改变速度时先阅读 runtime.Body.impulse 的单位。碰撞层、材质或休眠设置异常时查看 `body.explain('gravity_enabled')`、`world.get_statistics()`，不要仅凭开关名判断已生效。

## 3. 客户端补光

初始化 `Lighting(client_api, daylight=...)` 并根据实际渲染后端调用 `select_backend`。OpenGL 需要后处理阶段和片元程序。RenderDragon 另需兼容的 writer 与 ShaderSDK 资源，参照 [后端验证](renderdragon-verification.md)。示例中只使用 OpenGL 测试替身。

- 每帧在同一时间基准调用 `follow(scene, actor, point, eye, seconds)`。owner 复用时更新同一盏灯，停止燃烧或卸载时传入 None 清除。
- 收到一次爆炸事件时调用 `burst(scene, point, eye, seconds, color)`。color 是 0xRRGGBB。不要每帧重放爆炸。
- 需要定向效果时分别调用 `scene.add_ray(profile, start, end, eye, seconds, width=.12)` 或 `scene.add_spot(profile, origin, direction, eye, seconds, length=6., angle=42.)`。width 是直径，angle 是完整锥角。
- 收集后每帧只执行一次 `scene.render(eye, seconds)`。退出世界或移除系统时调用 `scene.clear()`。用 `quality(0/1/2)` 选择关闭、8、16 的预算，光束会占用更多槽位。

## 4. 回归

```sh
python -B -m unittest discover -s tests
python -B tools/test_package.py
```

示例用替身检查施力、双阶段驱动、解绑、光源去重、显色阶段启用和回收。设备上还要确认双包实际加载版本，固定相机核对无光、暖光、冷光和过期四帧，再测离开世界重进。跨平台参考 [尽的 LIB](https://github.com/Wang-Xiao-Jin/jin-lib/blob/main/docs/platforms.md)。
