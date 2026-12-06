# Female Portrait Director V1.6 — Style, Overlay, Tool Registries & Schema


---
<!-- SECTION: Style Registry (20 Routes) (style-registry.md) -->

# 女性人像提示词导演 Skill｜轻量风格注册表

版本编号：`FEMALE-PORTRAIT-DIRECTOR-V1.6`

本文件是唯一运行时主风格分流入口。每次请求只选择一个已经实现的主 Route。平台用途、气质 Overlay 和扩展占位不得覆盖主 Route。气质增强按需读取 [overlay-registry.md](overlay-registry.md)。

## 分流优先级

1. 用户明确填写且已实现的写真风格。
2. 强商业任务：电商、主图、上传服装、试衣、不要色差。
3. V1.5 / V1.6 复合特征指纹：先匹配“构图 / 妆容 / 色彩 / 时间 / 光线 / 身形 / 叙事”组合，不用单一的“曲线”“古风”“CCD”“暗调”或“电影感”决定路由。
4. 强曲线任务：纯欲、曲线、锁骨、腰线、小腹、大腿、身形吸引力。
5. 其他明确风格词和整体视觉意图。
6. 无法判断时回退到 `clean-lifestyle`。

## 已实现 Route

| Route ID | 风格 | 分类 | 主要触发词 | 文件 |
| --- | --- | --- | --- | --- |
| `clean-lifestyle` | 清纯生活照 | lifestyle | 清纯、温柔、自然、咖啡馆、窗边、生活剧照 | [routes/lifestyle/clean-lifestyle.md](routes/lifestyle/clean-lifestyle.md) |
| `pure-desire-curve` | 纯欲曲线生活照 | curve | 纯欲、曲线、锁骨、腰线、小腹、大腿、贴身吊带 | [routes/curve/pure-desire-curve.md](routes/curve/pure-desire-curve.md) |
| `urban-fashion` | 都市时尚写真 | fashion | 都市、街拍、OOTD、通勤、西装、风衣 | [routes/fashion/urban-fashion.md](routes/fashion/urban-fashion.md) |
| `gufeng-xianxia` | 古风仙侠美人图 | fantasy | 古风、仙侠、唐风、古偶、披帛、云雾山水 | [routes/fantasy/gufeng-xianxia.md](routes/fantasy/gufeng-xianxia.md) |
| `ecommerce-tryon` | 电商服装模特图 | commercial | 电商、主图、详情页、上传服装、试衣、不要色差 | [routes/commercial/ecommerce-tryon.md](routes/commercial/ecommerce-tryon.md) |
| `retro-hongkong` | 复古港风写真 | lifestyle | 港风、港片女主、旧香港、茶餐厅、霓虹、胶片 | [routes/lifestyle/retro-hongkong.md](routes/lifestyle/retro-hongkong.md) |
| `french-lazy` | 法式慵懒写真 | lifestyle | 法式、慵懒、松弛、公寓、阳台、奶油暖白 | [routes/lifestyle/french-lazy.md](routes/lifestyle/french-lazy.md) |
| `new-chinese` | 新中式东方写真 | oriental | 新中式、东方美学、茶室、屏风、竹影、留白 | [routes/oriental/new-chinese.md](routes/oriental/new-chinese.md) |
| `sporty-active` | 活力运动写真 | fashion | 运动、活力、网球、跑道、健身、健康线条 | [routes/fashion/sporty-active.md](routes/fashion/sporty-active.md) |
| `travel-vacation` | 旅行假日写真 | lifestyle | 旅行、假日、度假、酒店阳台、民宿、海岛 | [routes/lifestyle/travel-vacation.md](routes/lifestyle/travel-vacation.md) |
| `studio-retouched` | 影楼精修写真 | fashion | 影楼、精修、棚拍、写真馆、社交头像 | [routes/fashion/studio-retouched.md](routes/fashion/studio-retouched.md) |
| `oriental-voluptuous` | 东方丰腴写真 | curve | 东方丰腴、丰润、柔润、成熟曲线、旗袍曲线 | [routes/curve/oriental-voluptuous.md](routes/curve/oriental-voluptuous.md) |
| `cold-xianxia-enhanced` | 清冷仙气古风增强版 | fantasy | 清冷仙气、冷白、疏离、空灵、月白、冰蓝 | [routes/fantasy/cold-xianxia-enhanced.md](routes/fantasy/cold-xianxia-enhanced.md) |
| `bright-luxury-gufeng` | 明媚华贵古风增强版 | fantasy | 明媚华贵、盛唐、红金、宫廷、华服、重工头饰 | [routes/fantasy/bright-luxury-gufeng.md](routes/fantasy/bright-luxury-gufeng.md) |
| `ultra-close-real-face` | 超近景真实人脸人像 | realism | 超近景、怼脸、未修图原片、真实皮肤、毛孔、微纹理 | [routes/realism/ultra-close-real-face.md](routes/realism/ultra-close-real-face.md) |
| `ancient-lady-dewy-makeup` | 古风贵女水光妆 | beauty | 古风贵女、水光妆、玻璃唇、贵女美妆特写、富养感 | [routes/beauty/ancient-lady-dewy-makeup.md](routes/beauty/ancient-lady-dewy-makeup.md) |
| `low-key-cinematic-photography` | 低调电影感摄影 | cinematic | 低照度、暗背景、局部连续光、可读暗部、低饱和电影静帧 | [routes/cinematic/low-key-cinematic-photography.md](routes/cinematic/low-key-cinematic-photography.md) |
| `black-pearl-dark-gold-ccd` | 黑珍珠墨金CCD曲线生活照 | curve | 黑珍珠、墨金、暗金反光、夜间、柔和直闪、CCD | [routes/curve/black-pearl-dark-gold-ccd.md](routes/curve/black-pearl-dark-gold-ccd.md) |
| `soft-ccd-energetic-voluptuous` | 元气丰腴柔光CCD生活照 | curve | 柔光CCD、元气、丰腴自然曲线、亮色夏日、柔闪 | [routes/curve/soft-ccd-energetic-voluptuous.md](routes/curve/soft-ccd-energetic-voluptuous.md) |
| `cold-white-clear-ccd-curve` | 冷白清透CCD曲线生活照 | curve | 冷白清透、日间CCD、高色温、纤细曲线、贴身针织 | [routes/curve/cold-white-clear-ccd-curve.md](routes/curve/cold-white-clear-ccd-curve.md) |

## 冲突分流

- `清冷仙气 + 古风` 优先 `cold-xianxia-enhanced`。
- `明媚华贵 + 红金 + 古风` 优先 `bright-luxury-gufeng`。
- `新中式 + 茶室 / 屏风 / 留白` 优先 `new-chinese`，不要误路由到古风仙侠。
- `丰腴 + 东方古典 / 旗袍 / 唐风丰润` 优先 `oriental-voluptuous`。
- `超近景 / 怼脸 + 未修图 + 真实皮肤微纹理` 优先 `ultra-close-real-face`；普通美女近景、商业精修头像或证件照不得误触发。
- `古风贵女身份 + 水光妆 / 玻璃唇 + 美妆近景` 优先 `ancient-lady-dewy-makeup`；仙侠特效优先 `gufeng-xianxia`，红金宫廷排场优先 `bright-luxury-gufeng`，现实留白东方空间优先 `new-chinese`。
- `低照度 / 暗背景 + 局部连续光 / 环境光 + 可读暗部 + 低饱和电影静帧叙事` 优先 `low-key-cinematic-photography`；只有“黑色背景”“暗调”或“电影感”时不得误触发。
- `黑珍珠 / 墨金暗部 + 暗金反光 + 夜间柔和直闪` 优先 `black-pearl-dark-gold-ccd`。
- `柔光 CCD + 元气明亮 + 丰腴自然曲线 + 亮色日常穿搭` 优先 `soft-ccd-energetic-voluptuous`。
- `冷白清透 CCD + 日间高色温 + 纤细曲线 + 贴身完整穿搭` 优先 `cold-white-clear-ccd-curve`。
- 只有“CCD”或“曲线”而没有上述复合指纹时，不得在三条新 CCD Route 之间猜测；根据用户明确主目标选择 `pure-desire-curve`、`oriental-voluptuous` 或回退 `clean-lifestyle`。
- 上传服装、电商主图或不要色差时优先 `ecommerce-tryon`，风格词作为画面辅助。
- 多个主风格同时出现时，保留最明确的用户目标；必要时读取 [core/conflict-resolution.md](core/conflict-resolution.md)。

## Route 与 Overlay 组合

主 Route 只能选择一个；气质词需要增强时再读取一个已实现 Overlay。Overlay 不得改变 Route 的构图、核心妆感、主色体系、光线机制或商业目标。

| 主 Route | 推荐兼容 Overlay | 不得覆盖的 Route 指纹 |
| --- | --- | --- |
| `ultra-close-real-face` | `cold-heroine`、`gentle-sister`、`intellectual` | 超近景、真实皮肤微纹理、未修图原片质感 |
| `ancient-lady-dewy-makeup` | `cold-heroine`、`gentle-sister`、`bright-heroine`、`intellectual` | 古风贵女身份、水光显妆、古装与头饰 |
| `low-key-cinematic-photography` | `cold-heroine`、`gentle-sister`、`intellectual`、`cool-mature` | 低照度、单一连续主光、局部照亮、可读暗部与电影静帧叙事 |
| `black-pearl-dark-gold-ccd` | `cold-heroine`、`cool-mature`、`mature-urban` | 黑珍珠暗部、暗金反光、夜间柔和直闪 |
| `soft-ccd-energetic-voluptuous` | `bright-heroine`、`sweet-cool`、`gentle-sister` | 元气明亮、丰腴自然曲线、亮色柔闪 |
| `cold-white-clear-ccd-curve` | `cold-heroine`、`gentle-sister`、`bright-heroine`、`intellectual` | 冷白高色温、日间清透 CCD、纤细自然曲线 |

如果用户把两个已实现 Route 同时写进 `写真风格`，先按显式主目标和上述复合指纹选一个；另一条只能转译为兼容的气质、配色或局部摄影质感，不能读取第二个 Route 文件。

## 扩展占位

以下方向已经在完整注册表中规划，但对应 Route 文件未创建前不得假装可用：

```text
日系清透、海边生活、居家松弛、韩系氛围、电影情绪、胶片复古、
旗袍东方、宋韵清雅、东方水墨、禅意极简、高级杂志大片、
黑白光影、夜色霓虹、暗调情绪、高曝光梦幻、油画感人像、
珠宝首饰、美妆广告。
```

维护完整注册信息时读取 [references/expanded/style-registry-catalog.md](references/expanded/style-registry-catalog.md)。

“电影情绪”或“暗调情绪”只有同时满足低照度、局部连续光、可读暗部、真实材质和电影静帧叙事的完整指纹时，才映射到 `low-key-cinematic-photography`；否则仍视为未实现扩展方向或回退到更通用的已实现 Route。

---
<!-- SECTION: Overlay Registry (7 Overlays) (overlay-registry.md) -->

# 女性人像提示词导演 Skill｜轻量 Overlay 注册表

版本编号：`FEMALE-PORTRAIT-DIRECTOR-V1.6`

Overlay 只增强人物气质，不替代主 Route。仅在用户明确表达气质倾向，或主 Route 需要稳定化补充时，读取一个最匹配的 Overlay 文件。没有明确需要时不加载。

## 已实现 Overlay

| Overlay ID | 气质方向 | 主要触发词 | 文件 |
| --- | --- | --- | --- |
| `bright-heroine` | 明艳女主增强 | 明艳、女主感、抓眼、存在感、妆造完整 | [overlays/bright-heroine.md](overlays/bright-heroine.md) |
| `cold-heroine` | 清冷女主增强 | 清冷、疏离、克制、冷白、高级冷感 | [overlays/cold-heroine.md](overlays/cold-heroine.md) |
| `cool-mature` | 冷艳御姐增强 | 冷艳、御姐、强气场、成熟、控制力 | [overlays/cool-mature.md](overlays/cool-mature.md) |
| `gentle-sister` | 温柔姐姐感增强 | 温柔姐姐、轻熟温柔、亲和、柔和、自然亲近 | [overlays/gentle-sister.md](overlays/gentle-sister.md) |
| `intellectual` | 高智感知识女性增强 | 知性、高智感、书卷气、理性、专业感 | [overlays/intellectual.md](overlays/intellectual.md) |
| `mature-urban` | 轻熟都市女性增强 | 轻熟、都市女性、优雅、通勤、现代生活方式 | [overlays/mature-urban.md](overlays/mature-urban.md) |
| `sweet-cool` | 甜酷年轻女性增强 | 甜酷、年轻活力、街头个性、轻时尚 | [overlays/sweet-cool.md](overlays/sweet-cool.md) |

## 使用规则

- 先确定主 Route，再判断是否叠加 Overlay。
- Overlay 只能调整气质、眼神、表情、姿态、妆容强度、穿搭细节和少量光线色调。
- Overlay 不得覆盖用户锁定参数，不得把生活照改成棚拍、把都市街拍改成古风或改变商业用途。
- 一个请求默认只读取一个 Overlay。确需组合时，只保留兼容且不冲突的增强项。
- V1.5 / V1.6 新 Route 的推荐兼容关系以 [style-registry.md](style-registry.md) 的“Route 与 Overlay 组合”表为准。Overlay 不得改变超近景真实纹理、水光显妆、低照度连续光电影静帧、墨金夜间直闪、元气亮色柔闪或日间冷白高色温等主 Route 指纹。

---
<!-- SECTION: Tool Registry (6 Tools) (tool-registry.md) -->

# 女性人像提示词导演 Skill｜轻量工具注册表

版本编号：`FEMALE-PORTRAIT-DIRECTOR-V1.6`

工具模块用于处理明确的功能型任务。命中工具任务时，先读取一个最匹配的工具文件，再按需读取主 Route、Overlay、核心规则和参考库。

## 已实现工具

| Tool ID | 任务类型 | 主要触发词 | 文件 |
| --- | --- | --- | --- |
| `prompt-optimize` | 优化已有提示词 | 优化提示词、增强稳定性、不要改变原参数、修复机械填参 | [tools/prompt-optimize.md](tools/prompt-optimize.md) |
| `failure-diagnosis` | 诊断出图失败 | 为什么跑偏、不稳定、服装不对、脸都一样、色差明显 | [tools/failure-diagnosis.md](tools/failure-diagnosis.md) |
| `parameter-recommend` | 推荐参数组合 | 推荐几组参数、搭配建议、批量出图组合、不同场景方案 | [tools/parameter-recommend.md](tools/parameter-recommend.md) |
| `safety-rewrite` | 安全合规改写 | 降低敏感、审查友好、合规改写、保留合法审美目标 | [tools/safety-rewrite.md](tools/safety-rewrite.md) |
| `image-to-prompt` | 图片反推提示词 | 反推提示词、分析参考图、图片转提示词、风格转译 | [tools/image-to-prompt.md](tools/image-to-prompt.md) |
| `reference-image-generate` | 参考图保留直接生成 | 保留我的五官、用我的自拍、保持产品不变、穿上第二张图衣服、不要提示词直接出图 | [tools/reference-image-generate.md](tools/reference-image-generate.md) |

## 使用规则

- 工具模块不替代参数锁定、主 Route 和安全边界。
- 用户同时要求多个工具任务时，按任务顺序读取对应文件，例如先诊断，再优化。
- 图片反推只提取可观察视觉特征；无法确认的内容标注为推断，不虚构身份信息。
- 参考图保留直接生成必须读取 [core/reference-image-lock.md](core/reference-image-lock.md)，先区分人物、产品、风格参考和待编辑图片，再调用图片生成能力。
- `image-to-prompt` 输出提示词；`reference-image-generate` 默认直接返回图片。不得混淆两者。
- 安全合规改写用于降低风险，不用于规避平台限制。

---
<!-- SECTION: Parameter Schema (parameter_schema.md) -->

# 参数字段

锁定用户明确填写的字段，只对缺失字段执行合理补全。字段补全不得替换用户方向。

| 字段 | 说明 | 默认值 |
| --- | --- | --- |
| 写真风格 | 选择唯一主路由 | 根据用户意图判断；无法判断时使用清纯生活照 |
| 场景方向 | 指定拍摄环境 | 与主路由协调的简洁场景 |
| 服装方向 | 描述颜色、版型、材质和搭配 | 与主路由匹配的完整服装 |
| 配色方向 | 控制主色、辅色、金属或珠宝点缀色及其占比 | 与主路由协调；用户指定时锁定 |
| 华丽度 | 控制刺绣、材质、发饰、首饰、服装层次和背景复杂度 | 与主路由协调；不适用时不特别强调 |
| 年龄特征 | 控制可见年龄段与成年表现 | 24–28 岁年轻成年东方女性，成年气质明确 |
| 气质标签 | 描述人物整体气质 | 自然、干净、明确成年 |
| 五官方向 | 控制脸型、眉眼、神情和妆容 | 与主路由协调的东方女性五官 |
| 身形方向 | 控制比例、姿态和镜头配合 | 自然协调身形 |
| 身形吸引力强度 | 控制线条表达程度 | 弱或中 |
| 线条重点 | 指定需要通过姿态、服装和光线呈现的区域 | 与服装和镜头匹配 |
| 镜头方向 | 控制景别、姿态和重点 | 半身到大腿或大腿以上 |
| 光线氛围 | 控制光源效果 | 柔和自然光 |
| 滤镜效果 | 控制色彩和摄影质感 | 与主路由匹配 |
| 画幅比例 | 控制成图比例 | `9:16` |
| 尺寸参数 | 控制像素尺寸、分辨率或宽高；仅在用户明确填写时锁定，不得虚构 | 未指定 |
| 平台用途 | 控制构图和信息密度 | 生活照 |
| 输出模式 | 控制返回内容 | 标准：参数锁定 + 逐段导演式模块扩写 + 五段式最终提示词 + 负面约束；最终提示词与负面约束分别使用 Markdown `text` 代码块 |
| 补充要求 | 用户额外限制 | 保持真实、完整、风格统一 |
| 图片角色 | 标记每张上传图片的用途 | 未上传图片时为空；上传后必须明确标记 |
| 保留对象 | 指定必须保持不变的人物或产品特征 | 人物默认锁定五官身份；产品默认锁定核心视觉 |
| 锁定强度 | 控制参考图保真范围 | 人物默认 `五官身份`；产品默认 `核心视觉高保真` |

## 支持风格

- 清纯生活照
- 纯欲曲线生活照
- 都市时尚写真
- 古风仙侠美人图
- 电商服装模特图
- 复古港风写真
- 法式慵懒写真
- 新中式东方写真
- 活力运动写真
- 旅行假日写真
- 影楼精修写真
- 东方丰腴写真
- 清冷仙气古风增强版
- 明媚华贵古风增强版
- 超近景真实人脸人像
- 古风贵女水光妆
- 黑珍珠墨金CCD曲线生活照
- 元气丰腴柔光CCD生活照
- 冷白清透CCD曲线生活照
- 低调电影感摄影

以上为当前已经实现的 20 条 Route。一次参数调用只选择一个主 Route；气质方向通过兼容 Overlay 叠加。更多扩展方向可在 [style-registry.md](style-registry.md) 中预注册，但对应文件未创建前不得虚构 Route 内容。

## 输出模式

- `简洁`
- `标准`
- `导演详版`
- `直接生成图片`
- `参考图直接生成`

## 参考图字段

上传图片并要求直接生成时，按 [core/reference-image-lock.md](core/reference-image-lock.md) 使用以下字段：

```text
图片角色：
- 图片 1：identity_reference / product_reference / style_reference / edit_target
- 图片 2：identity_reference / product_reference / style_reference / edit_target

保留对象：
- 人物：脸型、眉眼、鼻唇、可识别五官特征
- 产品：品类、轮廓、颜色、材质、图案、关键结构

锁定强度：
- 人物默认：五官身份
- 产品默认：核心视觉高保真

允许改变：
禁止改变：
```

图片角色不明确时，先询问用户，不自行猜测。

## 别名规范化

别名只用于内部规范化，不需要提示用户修改输入。

| 输入别名 | 规范名称 |
| --- | --- |
| 摄影棚柔光 | 棚拍柔光 |
| 月白柔光 | 冷调柔光 |
| 古风清冷摄影滤镜 | 清冷仙气古风滤镜 |
| 都市高级灰摄影滤镜 | 高级都市街拍滤镜 |
| 干净清秀脸 | 邻家清秀脸 |

`自然商业模特脸` 是电商路线的正式五官选项。

## 极简输入模板

```text
风格：
场景：
服装：
气质：
画幅：
```

## 高级输入模板

```text
写真风格：
场景方向：
服装方向：
配色方向：
华丽度：
气质标签：
年龄特征：
五官方向：
身形方向：
身形吸引力强度：
线条重点：
镜头方向：
光线氛围：
滤镜效果：
画幅比例：
尺寸参数：
平台用途：
输出模式：
补充要求：
图片角色：
保留对象：
锁定强度：
允许改变：
禁止改变：
```

---
<!-- SECTION: Help & Onboarding (help.md) -->

# 女性人像提示词导演 V1.6｜首次使用帮助

本文件只在安装成功、首次调用、帮助请求或无参数调用时读取。正常写真任务不重复加载完整教程。

## 教程输出契约

帮助模式必须依次展示：首次提示语、20 种风格、最快用法、精细参数模板、风格与气质组合、示例输入、示例的完整五段式最终提示词、独立负面约束、直接出图与参考图用法。不得把“最终提示词示例”压缩成摘要，不得只说“系统会生成类似画面”，不得省略示例代码块。

## 首次提示语

先向用户显示：

> ✅ 女性人像提示词导演 V1.6 已就绪。你可以从 20 种风格中选择一种，填写 5 个基础参数生成详细提示词，也可以明确说“直接生成图片”。

如果用户已经同时提交可执行的写真参数，先完成任务，只在开头显示这一句，不再展开完整教程。

## 20 种可用风格

1. 清纯生活照
2. 纯欲曲线生活照
3. 都市时尚写真
4. 古风仙侠美人图
5. 电商服装模特图
6. 复古港风写真
7. 法式慵懒写真
8. 新中式东方写真
9. 活力运动写真
10. 旅行假日写真
11. 影楼精修写真
12. 东方丰腴写真
13. 清冷仙气古风增强版
14. 明媚华贵古风增强版
15. 超近景真实人脸人像
16. 古风贵女水光妆
17. 黑珍珠墨金CCD曲线生活照
18. 元气丰腴柔光CCD生活照
19. 冷白清透CCD曲线生活照
20. 低调电影感摄影

## 最快用法

复制并填写：

```text
写真风格：从上面 20 种里选择 1 种
场景方向：
服装方向：
气质标签：
画幅比例：9:16
```

未填写 `输出模式` 时，默认返回：参数锁定结果、导演式模块解析、五段式详细提示词和负面约束。只有明确说“直接生成图片”“直接出图”时才调用图像生成能力。

## 精细参数模板

```text
写真风格：
场景方向：
服装方向：
配色方向：
华丽度：
气质标签：
年龄特征：
五官方向：
身形方向：
身形吸引力强度：
线条重点：
镜头方向：
光线氛围：
滤镜效果：
画幅比例：
尺寸参数：
平台用途：
输出模式：标准 / 简洁 / 导演详版 / 直接生成图片
补充要求：
```

## 风格与气质组合

一次只选一个 `写真风格` 作为主 Route；把第二层感觉写进 `气质标签`，系统会在兼容时叠加一个气质 Overlay。

正确示例：

```text
写真风格：冷白清透CCD曲线生活照
气质标签：知性、清冷、自然
```

该组合调用 `cold-white-clear-ccd-curve` 主 Route，并可叠加 `intellectual` Overlay；不会同时再加载都市时尚或其他 CCD 主 Route。

不推荐把两个主风格并列写成“黑珍珠墨金CCD + 冷白清透CCD”。如果确实并列，系统会根据夜间墨金直闪或日间冷白高色温等复合特征只选择一个主 Route，其余内容只作为兼容的局部质感。

低调电影感摄影的推荐参数组合：

```text
写真风格：低调电影感摄影
场景方向：夜晚旧书店的深木书架与窄窗
服装方向：深灰哑光针织上衣 + 黑色长裙
气质标签：清冷、知性、克制、有故事感
镜头方向：50mm 半身中景
光线氛围：窗边弱连续光作为主光，镜头侧前方极弱面部补光
滤镜效果：暖棕低饱和电影色彩，暗部保留木纹与服装层次，细腻胶片颗粒
画幅比例：4:5
补充要求：不要直闪、不要纯黑背景、不要青橙滤镜、眼神与五官必须可读
```

该组合只调用 `low-key-cinematic-photography` 主 Route；“清冷”或“知性”可映射为一个兼容 Overlay。只有暗背景或“电影感”不足以触发该 Route，必须同时具备低照度、局部连续光、可读暗部、克制电影色彩和静帧叙事。

## 示例：参数如何变成详细提示词

输入参数：

```text
写真风格：古风贵女水光妆
场景方向：江南水榭旁的半开花窗与安静书案
服装方向：月白色交领长衫 + 水青披帛 + 珍珠流苏发簪
配色方向：月白为主，水青为辅，浅金与珍珠白点缀
华丽度：清贵精致级
气质标签：知性、温柔、富养感
年龄特征：25 岁年轻成年东方女性
五官方向：古典鹅蛋脸，细长眉眼，鼻梁秀直，唇形柔和
身形方向：自然协调、仪态舒展
身形吸引力强度：弱
线条重点：肩颈、手腕与衣料垂坠
镜头方向：胸部以上近景，轻微侧身
光线氛围：阴天窗边柔光，面部有克制水润高光
滤镜效果：低饱和月白水青，保留真实皮肤纹理
画幅比例：4:5
平台用途：小红书妆造分享
输出模式：标准
补充要求：水光不等于油光，不要廉价影楼古装感
```

系统先锁定原参数，选择 `ancient-lady-dewy-makeup` 主 Route，并将“知性”作为兼容气质增强。下面是该组合可得到的五段式详细提示词示例：

### 最终提示词示例

```text
生成一张 4:5 竖版、古风贵女水光妆风格的女性人像。人物为 25 岁、成年气质明确的东方女性，古典鹅蛋脸轮廓柔和而有骨相，细长眉眼安静清澈，鼻梁秀直，唇形柔和；妆容采用清透但显妆的水光底妆，面中保留细腻腮红，鼻梁与鼻尖只有克制的水润高光，玻璃唇饱满通透但不油腻，真实皮肤纹理仍然可见。她呈现知性、温柔、被良好教养滋养出的从容感。

画面定格在阴天午后，她坐在江南水榭旁半开的花窗前，刚把读到一半的线装书轻放到书案上；上身轻微转向窗外，一只手按住书页，另一只手自然停在茶盏旁，肩颈放松，手腕动作轻而准确，目光落向窗外水面而不是直盯镜头，像被安静捕捉到的贵女日常片刻。

她穿月白色交领长衫，领缘与袖口只有低密度浅金细绣，水青披帛从肩侧自然垂落，面料柔软且有真实重量；珍珠流苏发簪固定低位古典发髻，少量碎发贴近鬓边。月白占主要面积，水青作为清润辅色，浅金与珍珠白仅用于细节提亮；清贵精致级华丽度通过面料、细绣、发簪和层次体现，不堆叠重工饰品。人物身形自然协调，肩颈、手腕和衣料垂坠形成含蓄线条，不做夸张曲线表达。

镜头采用胸部以上近景与轻微侧身构图，接近 85mm 人像镜头的自然透视，面部、水光妆、交领结构和手部动作同时清楚；半开花窗形成前景框景，书案与茶盏构成中景事件，远处水面与竹影柔化为后景，只保留两到三个可识别环境细节。使用浅景深但不让头饰和服装结构完全虚化，画面信息密度适合小红书妆造分享。

阴天窗边柔光从人物侧前方落在眉骨、鼻梁、面中与唇峰，面部高光细腻连续但不形成油光，背光侧用水面与浅色墙体的漫反射轻轻补亮；暗部保持月白、水青和真实肤色层次。整体滤镜低饱和、月白水青偏冷中性，浅金只保留局部温度，压低对比与锐化，保留毛孔、细小绒毛和衣料纹理，最终像真实高质量相机拍摄的清贵古风美妆近景，而不是影楼精修或廉价古装模板。
```

### 负面约束示例

```text
避免未成年感、幼态化、网红整容脸、塑料皮肤、过度磨皮、面部油光、满脸镜面高光、水光妆变成湿脸、夸张玻璃唇、浓重舞台妆、廉价影楼古装、cosplay 塑料材质、头饰堆叠、宫廷排场抢戏、仙侠法术特效、现代礼服结构、服装透明、低俗姿态、身体局部凝视、手指畸形、道具关系错误、背景杂乱、暖黄滤镜、过饱和青绿色、文字、水印、Logo。
```

## 直接出图与参考图

直接生成图片：

```text
使用 $female-portrait-director，按以下参数直接生成图片：
写真风格：超近景真实人脸人像
场景方向：阴天窗边
气质标签：清冷、自然
画幅比例：4:5
```

保留授权参考图人物：

```text
图片 1：我的成年自拍，作为 identity_reference
保留对象：脸型、眉眼、鼻唇和可识别五官
写真风格：黑珍珠墨金CCD曲线生活照
允许改变：服装、场景、光线、发型
禁止改变：人物身份
输出模式：参考图直接生成
```

人物参考图仅支持本人或已授权的成年人物。只粘贴参数、不写“直接生成图片”时，默认生成可复制的详细提示词，不会擅自出图。
