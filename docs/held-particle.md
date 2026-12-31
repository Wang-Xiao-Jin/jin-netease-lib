# 第一人称持物粒子

`HeldParticle` 适合贴着手持物移动的短焰、辉光或火星。它读取玩家骨骼矩阵，将物品上的一个点投影到相机前，并移动同一个原生粒子发射器。离开喷口后应留在世界中的弹道和尾迹需要另行计算世界起点。

## 只取发射起点

用 `HeldProjection(offset, depth, eye_y, hand_fov, bone='rightitem')` 初始化一次。发射时调用 `point(render, camera)`，取得该帧定位器对应的世界坐标，骨骼或视野不可用时返回 `None`。它不创建发射器。宿主可在检查近墙遮挡后用这个点作为本地尾迹起点，后续轨迹仍由世界坐标决定。服务端碰撞和其他玩家的视角继续用实际发射位置。

投影、原生粒子、手持注册和骑乘相机均可独立于补光模块导入。OpenGL 与 RenderDragon 的材质和补光能力需分别验收，切换补光配置不能证明游戏已切换渲染后端。

## 客户端接入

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

## 验证

在网易 Windows 3.10.0.503119 上，玩家可以查询 `rightitem`，附着物内部子骨骼可能返回空。先把原生持物骨骼作为对照，再查实际资源和矩阵。检查水平、仰视、俯视、近墙、挥臂、换槽和切换视角。仰视时观察全屏，头顶放大的粒子可能在平视时完全离开画面。换皮肤、平台、引擎或握姿要重新确认轴向与投影。
