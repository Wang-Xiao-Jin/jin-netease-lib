# 手持粒子的 RenderDragon 调研

正式运行时的 GPU 路径使用 OpenGL 顶点着色器。以下试件仅供独立开发环境验证，没有加入自动回退列表，也不会随运行时包加载。

## 接口边界

网易 [ShaderSDK 概述](https://mc.163.com/dev/mcmanual/mc-dev/mcdocs/4-ShaderSDK/0-概述.html) 的 r21u12 参考定义了 Custom Surface Shader。按[根类型与材质映射](https://mc.163.com/dev/mcmanual/mc-dev/mcdocs/4-ShaderSDK/API参考/6-根类型与材质映射.html)，第一人称物品可以从 ItemInHand 入手。2027-01-02 在 Windows 3.11.0.499929 的 DragonSurfService/MaterialTargets.json 中确认有 ItemInHand、Actor、Particle，ItemInHand 对应 9 个材质变体。具体附着物匹配哪个变体仍需客户端验证。此版本 ItemInHand 的 allowedIntrinsicFamilies 为空，需实测编译器对类型查询的处理。

[入口函数](https://mc.163.com/dev/mcmanual/mc-dev/mcdocs/4-ShaderSDK/API参考/1-入口函数.html) 接收只读 UV、世界位置和可改写的表面输出。[标准表面输出](https://mc.163.com/dev/mcmanual/mc-dev/mcdocs/4-ShaderSDK/API参考/2-标准表面输出.html) 的颜色和透明度可以用于片元合成，没有公开与 OpenGL 顶点位移相同的写入口。仅凭此接口不能把同一份 GLSL 顶点代码直接移植。其他材质接口仍需单独确认。

## 隔离试件

使用独立物品 ID 和单独覆盖火口范围的测试网格，UV 取 0 到 1。着色器作用于目标物品的整个 UV 区域。不要把测试 ID 换成有机身和手臂的正式物品。以下两份工程须分次加载。

```powershell
py -3 -B tools/dragon_hand.py build/hand-marker --item demo:probe --marker
py -3 -B tools/dragon_hand.py build/hand-flame --item demo:probe
uv run --no-project --with moderngl python -B tools/check_hand_gpu.py
```

1. 先用固定洋红色验证 ItemInHand 路由。[内置函数](https://mc.163.com/dev/mcmanual/mc-dev/mcdocs/4-ShaderSDK/API参考/5-内置函数.html) 中 getItemType 与 str_hash 共同过滤目标物品。对照普通物品、空手和第三人称。若未命中，先查材质变体，避免去掉过滤导致整类物品变色。
2. 只在路由命中后测试火星。每片元计算八颗不同年龄的方形火星，按从旧到新的顺序叠加。需要确认网格覆盖范围、透视、透明混合和深度遮挡。与 OpenGL 不同，着色计算本身无法把网格扩展到画面中的其他位置。
3. 通过 [Exposed 属性](https://mc.163.com/dev/mcmanual/mc-dev/mcdocs/4-ShaderSDK/API参考/3-属性.html) 向 JinHandTime 传入累计秒数。未接入写入器时保持初值。公开的 [MinecraftElapsedFrameTime](https://mc.163.com/dev/mcmanual/mc-dev/mcdocs/4-ShaderSDK/API参考/4-内置属性.html) 描述为当前帧时长，不能直接当作累计时钟。分别提交 0.01、0.05 并核对画面，再做连续时间、切槽和高速移动验收。

## 证据

独立 GPU 测试用 ModernGL 模拟 CSS 的表面结构和类型筛选，直接编译生成的函数体。2027-01-02 在 RTX 3060 Laptop GPU 上对 64×128 像素缓冲区回读。非目标保持全蓝，目标标记全洋红，火星同时具有透明区和有色区，两个时间点输出不同。另对两份 OpenGL 顶点与片元着色器做了编译链接检查。

此测试未使用网易编译器，不证明正式客户端能加载工程、识别附着物或更新 Exposed。未完成上述验证前，渲染龙宿主应传 gpu_ready=False，优先用原生回退。参见[既有渲染龙工具验证](renderdragon-verification.md)。

## 2027-01-02 客户端标记对照

Windows 3.11.0.499929 的独立测试世界沿用 CSS 专用包，在原有地形试件旁增加一份 ItemInHand 标记工程，目标 ID 为 minecraft:stick。首个检查只验证挂载工程源文件后能否出现固定色，不接入时间参数。进入第一人称 HUD 后回读主手 ID，木棍呈普通棕色，对照用烈焰棒也保持原色。测试后恢复空槽和视角，移除临时工程。

此运行没有通过 ShaderSDK 会话编译和推送工程，也未从本次日志取得确定的后端标志。未见固定色只能说明本次部署没有产生预期画面，不能归因到某个编译阶段或推断 RenderDragon 不支持手持着色。当前原型不具备可替换 OpenGL 顶点展开的证据。仍需在已确认的 RenderDragon 目标上完成独立的编译、路由、时间、运动与遮挡验收。保留原生粒子回退。
