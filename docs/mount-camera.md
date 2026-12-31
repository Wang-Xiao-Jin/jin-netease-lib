# 骑乘视角

`MountCamera` 保留原生相机的跟随、碰撞和输入。它不调用 LockCamera，不更改玩家选择的视角。每个本地骑乘会话只保留一个实例。

```python
from jin_netease_lib.mount_camera import MountCamera

view = MountCamera(camera, offset_delta=(0, 0, distance), allow_inversion=True)

# On each local render frame
aim = view.update(player_view.GetPerspective(), rider_rotation.GetRot())

# On dismount, rider change, dimension change or system teardown
view.clear()
```

首次成功应用偏移时保存原值。`offset_delta` 默认为零，单位为格。普通坐骑可设 `allow_inversion=False`，只调整偏移，不改变俯仰。宿主负责判断是不是本地骑手、什么时候让驾驶朝向参与推进和模型更新，以及何时释放相机。不要在每帧重建实例。

`update` 输入为玩家俯仰与偏航（度），返回连续翻转的驾驶角。没有输入时返回上一次成功的朝向，首次可能为 None。可通过 `aim` 读取结果，或调用 `upright(aim)` 得到直立视角对应的角度。0、1、2 分别表示第一人称、后方和前方第三人称。倒置时切换视角会重新计算相机方向。离座调用 `clear()` 恢复原偏移并消除倒置横滚，重复调用安全。

原版在俯仰约 ±89.9° 时停止输入。当前实现会在接近极点时跨过限制，随后使用原生输入增量。新版本或其他输入设备需重新验证上下翻转、反向返回、切视角和倒置离座。脚本强设角度可以验证坐标，不能证明鼠标或触屏输入没有被锁定。
