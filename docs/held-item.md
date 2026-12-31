# 手持图标、模型与握姿

资源构建时使用 `held_item` 和 `held_pose` 返回的字典生成资源包。客户端只注册动画和手臂控制器。模型、贴图、动画名称、物品 ID、命名空间与物品时序由宿主提供。

| 画面 | 资源与行为包设置 |
| --- | --- |
| 原生 2D 图标 | `icon_offsets('icon')` 返回 None，省略 render_offsets。只需图标时无需附着物。需要定位器时可用 `sprite_model` 生成双面平面，保留原图标时在控制器隐藏 sprite，避免重影。 |
| 两个视角都用 3D | `icon_offsets('model')` 隐藏原生图标。同一几何用 `view_transform` 切换姿态。两套几何用 `attachable` 的 hand_geometry、hand_animation 和 `controller('c.is_first_person ? Geometry.hand : Geometry.default')`，只注册一个物品绑定。 |
| 第一人称 3D，第三人称图标 | `attachable(..., first_only=True)` 限制三维模型的绘制。给 `icon_offsets('model_icon', shift)` 传入标定过的图标平移，在第三人称给玩家注册 `icon_pose(position)` 补偿，保留原生图标。 |

## 资源示例

```python
from jin_netease_lib import held_item as hand, held_pose as pose

def build(model, grip):
    hand.rename_bone(model, 'root', 'tool_handle')
    hand.bind_model(model, 'geometry.demo.tool')
    desc = hand.attachable('demo:tool_held', 'geometry.demo.tool', 'textures/entity/demo/tool',
                           'controller.render.demo.tool', 'animation.demo.tool', 'demo:tool')
    track = {'loop': True, 'bones': {'held_slot': pose.held(grip)}}
    return model, desc, track, hand.controller(), hand.icon_offsets('model')
```

`bind_model`、`rename_bone` 原地更新几何与父链，动画引用由调用者维护。`attachable` 只返回 description，外层格式和资源写入由宿主负责。图标偏移写入行为包物品的 `netease:render_offsets`。

`Grip(wrist, yaw, pitch, arm_scale, item_scale, origin)` 以原版右手为基准，wrist 和 origin 为格，旋转为度，手臂比例为正数，物品比例取三轴向量。`arm(grip, position, rotation)` 返回叠加在空手动画上的位置与角度增量。将已按握姿方向转换的尖端和握点以模型单位传给 `locator_offset(grip, tip, pivot)`，结果可供 [HeldParticle](held-particle.md) 使用。自定义旋转、额外父骨骼和不同皮肤要先核对变换。

## 客户端注册

每位玩家保留一个 `PlayerBindings()`，传入 `register(render, poses, arm)`。poses 中每项依次为别名、完整动画名、Molang 条件。只给本地玩家提供 arm 元组，内容为控制器名和 `mainhand_condition([item_id])`。用 `arm_controller()` 创建原皮肤右臂和袖层的控制器。第三人称图标条件传 `first_person=False` 和宿主设置的 bound 实体标记，防止 UI 人偶缺少装备上下文。

返回失败时复用同一实例重试，成功的动画和脚本不会重复注册。重试次数由宿主控制，最后一次可用 `allow_missing_arm=True` 保留已成功的姿态。引擎恢复已有手臂控制器时，可令新注册状态的 arm_ready 为真。不要在每个渲染帧反复注册。

实机分别检查首次持有、快速换槽、前后第三人称、进入界面、离开视野后重新出现，以及原生图标、手臂和袖层的遮挡。
