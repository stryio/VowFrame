# VowFrame 后端

使用 Python 3.14，在 backend 目录运行：

```bash
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
.venv/bin/python -m pytest -q
```

依赖见 `requirements.txt`。上传照片的人脸检测和裁剪用到 `numpy` 和 `opencv-python-headless`，更新代码后需要安装：

```bash
uv pip install --python .venv/bin/python -r requirements.txt
```

HTTP 契约见 `../docs/API.md`。本轮实现项目、上传、样片、按风格拍组及任务控制；
模拟生成器原样返回第一张
参考照片，不会生成新的摄影作品。测试可以通过
`create_app(config=None, generator=None)` 注入生成器。

新建样片和拍组任务使用的提示词由 `../docs/prompts.md` 统一规范；已创建任务保留创建时的提示词快照。

默认操作流程：上传照片 → 选择风格、服饰并做好妆发 → 试拍样片 → 确认人物、服饰与整体效果 → 设计镜头并拍组照。
穿衣与样片的场景、光线、构图在同一次生成中完成（V7.19 起不再有单独的全身服饰定妆照）。
更换服饰或妆发后需要重新试拍才会采用新选择，已有样片与组照沿用创建时的快照。

化妆阶段的「精细调整」支持分别控制瘦脸、肤色提亮、遮瑕、下巴轮廓整理和法令纹淡化，
新娘与新郎分别保存。三档快捷预设会初始化这些选项，各项可以独立修改。
每张妆容记录保存生成时的完整设置；发型和侧脸继承所选妆容的设置，重试与跨风格复用不采用当前项目的新设置。
旧数据库启动时自动补列，已有图片和提示词不变。档位是生成方向，不能表示精确的瘦脸百分比。

V7.19 为 13 个在用风格分别设置代表镜头和拍摄方向，导演按主题安排表情、构图与场景连贯性。
韩系极简、森林森系、城市街拍新增服饰作为新默认；原服饰仍可选择，已有图片及任务快照不变。
V7.20 在原有风格之外新增九套参考主题：欧法千金、法式复古、主纱极简、白马仪式、蓝调夜景、
森系胶片、复古红棚、街拍故事、喜嫁新中式。V7.23 停用韩系极简、城市街拍、森林森系、新中式园林、玉龙雪山、酒店教堂、
高级光影；2026-11-06 再停用草坪花艺、湖畔洱海、黑色影棚、法式庄园，现有 11 个可选风格
（已有样片的项目仍可刷新这些停用风格的样片）。规格见
[`reference-styles.md`](../docs/reference-styles.md)，九套数据集中在 `app/reference_styles.py`。
样片展示图通过应用自身的生成器制作，可以先输出到审阅目录，检查后再替换展示资源：

```bash
.venv/bin/python scripts/make_examples.py styles --style korean_minimal --style forest_natural --style french_vintage --force --output-dir ../data/style-review/examples
.venv/bin/python scripts/make_examples.py outfits --style korean_minimal --style forest_natural --style french_vintage --output-dir ../data/style-review/examples
```

生成跟随应用「设置」中当前选择的图片服务与模型并计费，固定使用 1K；尚未初始化应用时使用本地配置，
`--pptoken` 可显式指定 PPTOKEN 的 GPT Image 2.5。原尺寸图片和实际提示词保存在
`data/examples_raw/styles/` 与 `data/examples_raw/outfits/`，失败请求不会自动重发。
服务鉴权或余额不足时停止发送尚未开始的请求，不自动切换到其他服务。

九套参考主题的整组审阅使用当前应用的导演、图片模型和样片参考模式；默认每套一张样片、四张组照：

```bash
.venv/bin/python scripts/review_reference_styles.py plan
.venv/bin/python scripts/review_reference_styles.py render
# Check every image in data/style-review/v720/ before publishing the catalogue samples.
.venv/bin/python scripts/review_reference_styles.py publish
```

`--style` 可重复指定主题，`--count` 支持 4、8、12、20。镜头方案、实际提示词、原图和请求记录
都留在审阅目录，不创建用户项目或任务。生成中断且留下请求记录时，不会在下一次运行时自动重发该张。
自动测试只能验证数据和流程；参考风格、人物关系、服饰一致性和光影必须查看实际成片。
审核过的代表样片可以用 `publish --samples-only` 单独接入页面；这不表示整组出图已完成，
组照仍须继续生成和审阅。`contact` 可在组照完成后制作参考图与实际成片的对照图。

运行时日志同时输出到控制台和 `<VOWFRAME_DATA_DIR>/logs/vowframe.log`，文件按
5 MB 轮转并保留 3 个备份。中断任务的 `error_code` 用于区分原因：
`interrupted_by_restart` 表示后端重启时请求仍在进行，`unknown_outcome` 表示生成请求
发出后连接中断，`download_failed` 表示图片已经生成但结果图片下载失败；三者都不会自动重发。

批量拍摄使用 `POST /api/projects/{id}/photo-batches`，请求必须引用已确认的导演草稿；
每张照片拥有独立的作品位置和任务，固定旧动作只用于展示和重组已有作品。
`/api/settings` 的 `batch_reference_mode`（`prompt_only` 或 `with_preview`）保存在
SQLite 的 `app_settings` 键值表中，并会影响之后新建的拍组任务。

### AI 导演运行细节

文字模型请求最多等待 120 秒读取响应，连接和写入等超时仍为 60 秒。
读取超时会单独提示，且不会自动重发请求。AI 导演使用 `gpt-6.*` 模型时默认发送 `reasoning_effort: "medium"`。
拍摄分镜请求使用 `temperature = 0.9`。响应允许带 Markdown 代码围栏或 JSON
对象前后的说明文字，解析时提取首个 `{` 到最后一个 `}` 之间的 JSON；无效响应会触发一次
带校验问题的重写。导演请求的传输、鉴权和服务错误写入常规运行日志，日志位置为
`<VOWFRAME_DATA_DIR>/logs/vowframe.log`，密钥会脱敏。

## 配置与运行

| 环境变量 | 默认值 |
| --- | --- |
| `VOWFRAME_DATA_DIR` | 仓库的 `data/` 目录 |
| `VOWFRAME_MAX_CONCURRENCY` | `4`（每个「接口 + 模型」各自的同时请求数，不是全局总数；PPTOKEN 的 gpt-image 模型固定最多 2，见 `task_manager.LANE_LIMITS`） |
| `VOWFRAME_GENERATOR` | 覆盖本地文件中的 `generator`；文件缺失时为 `mock` |
| `VOWFRAME_MOCK_DELAY` | `2` 秒 |
| `VOWFRAME_LOCAL_CONFIG` | 仓库的 `backend/config.local.json`；可指定其他配置文件路径 |

### 启用 88API 图片生成

从仓库根目录创建本地配置：

```bash
cp backend/config.local.example.json backend/config.local.json
```

在本地编辑 `backend/config.local.json`，将 `api_key` 替换成自己的 88API 密钥。
该文件已加入 `.gitignore`，请勿提交、打印或分享其中的密钥。不要复用或读取
图片生成 skill 的私有配置文件。配置示例：

```json
{
  "generator": "88api",
  "api_key": "sk-...",
  "base_url": "https://api.88api.ai",
  "model": "gpt-image-2",
  "timeout": 600,
  "aspect_ratio": "3:4",
  "resolution": "2K"
}
```

### 可选：PPTOKEN（V7.11）

想在设置页切换到 PPTOKEN 的生图服务时，在同一个文件里再加上它的密钥，然后重启后端：

```json
  "pptoken_api_key": "sk-...",
  "pptoken_base_url": "https://api.pptoken.cc"
```

AI 导演使用单独的密钥，不借用上面的生图密钥：88API 填 `director_api_key`，PPTOKEN 填 `director_pptoken_api_key`（在 PPTOKEN 控制台创建的 API Key，不是会员中心的登录 token）。两者都可以用自己的账号和额度；没有填的服务在设置页不能选，AI 导演当前服务缺密钥时会直接报错。服务在设置页「AI 导演」里切换，PPTOKEN 的模型默认是 `gpt-6.1-sol`。

`pptoken_base_url` 可以不写，默认就是这个地址。没有填 `pptoken_api_key` 时，设置页里的 PPTOKEN 是灰的，
不能选。PPTOKEN 用和 88API 相同的 `/v1/images/edits` 接口和同一套尺寸；它提供 GPT Image 2 和 GPT Image 2.5，
没有 Flare、Sunburst 和 Gemini。AI 导演的服务和密钥单独设置。

### 可选：火山方舟 Seedream 5.5（2026-11-13）

想用官方接口的 Seedream 5.5（`doubao-seedream-5-5-261028`）时，在同一个文件里加上火山方舟控制台的 API Key，然后重启后端：

```json
  "ark_api_key": "...",
  "ark_base_url": "https://ark.cn-beijing.volces.com/api/v3"
```

`ark_base_url` 可以不写。没有填 `ark_api_key` 时，设置页里的「火山方舟」是灰的。它只提供 Seedream 5.5，
走自己的 `/images/generations` JSON 接口（`app/ark.py`），参考图以 base64 放在 `image` 数组里，最多 10 张，
不加水印；最高 2K，所以不能用来洗图（4K），选它洗图会直接报错、不发请求。它不出文字，AI 导演不能选它。
局部编辑可以用「放大局部修」，其他三种方式不支持。

### 可选：火山引擎 2 倍超分（2026-11-28）

`app/upscale.py` 封装了火山引擎视觉智能的 2 倍超分接口（`lens_vida_nnsr`）。它不用 Bearer 密钥，而是用访问密钥对（Access Key / Secret Key）给每个请求签名，在同一个文件里加上：

```json
  "volc_access_key": "...",
  "volc_secret_key": "...",
  "volc_visual_base_url": "https://visual.volcengineapi.com"
```

`volc_visual_base_url` 可以不写。目前只有这个后端客户端（`VolcUpscaler(config).upscale(path)`），还没有接入任何页面或任务。
输入图限制：宽 50–2128、长 50–4064、不超过 5MB；超出时直接报错、不发请求，不会先缩小再放大。

AI 修脸在本地用 ONNX Runtime 运行 `jonathandinu/face-parsing`（SegFormer-B5）。模型安装在项目的
`data/models/face_parsing_segformer_b5_512.onnx`。新环境可直接复制这份 ONNX 文件，或在装有
`torch`、`transformers`、`safetensors` 和 `onnx` 的环境中，从项目根目录导出原始权重：

```bash
python backend/scripts/export_face_parser.py /path/to/model.safetensors
```

上传正面照和合照时，本地 ONNX Runtime 用 CPU 运行 FaceFusion 的 2DFAN4，测量眼睛和嘴的开合。权重放在
`data/models/2dfan4.onnx`，`data/` 不随 Git 分发。在项目根目录从已安装的 FaceFusion 复制：

```bash
mkdir -p data/models
cp /path/to/facefusion/.assets/models/2dfan4.onnx data/models/
```

第一次校验正面脸时加载模型。缺少权重或运行库时，上传接口返回 503 并提示安装。

选片斜水印使用随仓库提供的 `app/assets/proof_foreground_u2netp.onnx` 在本地识别前景，再在背景空处放置水印。
权重来自 [U-2-Net](https://github.com/xuebinqin/U-2-Net) 的轻量模型，由 [rembg](https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2netp.onnx) 提供 ONNX 文件，Apache 2.0 许可随模型附带。

没有本地文件时使用模拟生成器；设置 `VOWFRAME_GENERATOR=mock` 可以临时覆盖
文件中的真实生成器选择。配置在启动时读取，修改后需要重启。选择 `88api` 时，
缺少密钥或无效的图片参数会直接阻止启动，避免任务排队后才失败。`model` 仅用于
首次初始化默认模型；若配置中的模型不在内置列表中，服务会记录警告并使用
`gpt-image-2`，不会因该字段导致启动失败。

服务只接受 `/api/models` 返回的四个内置模型，并按注册表中的模型族选择请求格式：

- `gpt-image-2`、`gpt-image-2.5-flare`、`gpt-image-2.5-sunburst`：OpenAI 请求格式。
- `gemini-nano-banana-2.1`：Gemini 请求格式。

其他模型 ID 均不接受。默认模型通过 `/api/settings` 修改并保存在 SQLite，立即对新任务生效，
无需重启。任务可在创建样片时通过 `model` 指定模型；省略时使用当前默认值。所有请求只生成
一张图片；参考图保持新娘在前、新郎在后的顺序。
OpenAI 系列使用 `/v1/images/edits` 的 `image[]` multipart 文件字段，固定发送 `quality: high`，根据比例和
分辨率映射像素尺寸，例如 `3:4` + `2K` 为 `1536x2048`。返回的尺寸和要求不同时图片照常保留，日志记录一条警告，成片和版本历史显示「尺寸不符」。
Gemini 系列使用 `/v1/chat/completions`，内容依次为参考图 data URI、提示词，
图片设置放在 `extra_body.google.image_config`。

两类模型均支持 `1K`、`2K`、`4K`。由于请求比例需要对所有可选模型都有效，配置的
`aspect_ratio` 必须同时被 OpenAI 和 Gemini 支持；当前共有 `1:1`、`2:3`、`3:2`、
`3:4`、`4:3`、`9:16`、`16:9`、`21:9`。

**真实调用会产生费用。** 读取超时并不代表生成失败，服务端可能已经收到请求并扣费。
此时任务会中断，用户确认后才能重新生成；重新请求可能再次收费。返回图片链接后
下载失败也会中断，不能把下载失败当作生成请求未发送。密钥不会进入任务配置快照或
健康接口，服务商错误只进入脱敏日志，用户只看到中文提示。

测试强制使用模拟生成器；88API 测试通过 `httpx.MockTransport` 模拟所有请求，
不访问真实服务，不产生费用。

存在 `frontend/dist` 时，服务同时提供静态文件和单页应用的导航回退。
`/api` 路径始终返回后端接口结果或统一格式的中文错误。

使用单个服务进程启动。多个 Uvicorn 工作进程会分别执行启动恢复，并分别
限制并发数量，当前阶段没有实现多进程调度协调。

## 调度与保存

生成后的自动修脸默认采用 `split`：先用 AI 只修新娘，再用 FaceFusion 只换新郎。
AI 只接收成片和新娘的参考图，优先使用化妆后、改发型前的照片；新郎使用成片原本的新郎造型照。
新郎任务与新娘修图版本在同一个事务里保存，评分期间批次仍在处理，支持暂停、继续、中断和重启恢复。
新郎换脸失败后重试只执行本地换脸，不重复付费的新娘修图。未配置 FaceFusion 时只修新娘，设置页会显示原因。
旧数据库中用户已选定的模式保留，可在「设置 → 生成后自动修脸」选择「新娘 AI 修脸 + 新郎 FaceFusion」。
手动「AI 修脸」可选择只修新娘、只修新郎或两人都修。原图和修脸结果均保留在历史版本中。

成片、造型和妆容候选同时保存 ArcFace 与 LVFace 相似度；自动选片和修脸判断仍只使用 ArcFace，LVFace 先用于并列观察。根目录的 `LVFace-B_Glint360K.onnx` 由 FaceFusion 配置的 CUDA 推理环境加载。`backend/scripts/recalculate_project_face_scores.py --project-name "项目名"` 可重算该项目全部历史成片、造型和妆容图片；运行前须等该项目的生成和评分任务结束。

样片和相册作品的菜单增加「局部编辑…」：在照片上画圈或用画笔标记，再填写修改要求；
「填入修手要求」可快速填写手指结构、遮挡和握物关系的修复要求。支持撤销、清空和手机触摸绘制。
默认「放大局部修」把标记区域连同上下文裁出并放大到 1024×1024，发送干净局部图及带标记副本，修好后只把标记区域贴回原图。
「标记参考（兼容）」则把干净整图和带圈整图副本作为两张图发送，原图在第一位。
另提供原生独立 `markup` 与透明 `mask`，两者不会混用或在失败时自动切换。
整图局部编辑使用 `medium`、`auto` 和 PNG；放大局部修使用配置的质量及 1024×1024，不改变普通生成及 4K 洗图设置。
提交锁定编辑器打开时的版本；重复提交复用同一个任务，手动重试保留原来的标记和模型设置。

2026-11-08 的合成图验证：PPTOKEN 拒绝 `markup` 文件字段，因此该服务的原生圈选选项禁用；
它接受 `mask`，但九宫格样例修改了错误位置，界面提示检查效果。默认标记参考方式在同一个样例中
只修改了圈内方块并去除了红圈。88API 因账户余额不足，未完成原生标记效果验证。
上述验证针对标记接口，不代表真实手部修复效果。

2026-11-09 新增手部诊断：在「修手…」或「局部编辑…」中圈选后点击「分析圈选手部」，
使用设置里的 AI 导演服务、模型和独立文字模型密钥，发送方向校正后的整图、干净局部图及标记定位副本。
模型需支持图片输入。诊断展示可见证据、具体问题、修复目标、保留要求和无法确认的部分，并生成可编辑的具体修复提示词。
正常遮挡不按缺指处理，局部归属不明也不会否决其余可见缺陷的定向修复。
对于整体动作可辨认但指节关系含糊的区域，模型可返回 `reconstruct` 建议，描述合理的局部连接与接触安排，用户点击「使用此重建方案」后才填入修改要求。
这与已确认的畸形诊断明确区分；真正无法辨认或范围不足时仍返回 `uncertain`。手动补充的修改目标会作为待核查提示传给模型，不当作图像证据。
每次分析独立计文字模型费用，不自动提交修图，也不在失败时切换模型或重试。
「自动找问题手（实验）」不要求先画圈，返回疑似问题区域；所有候选（包括 `uncertain`）均可点击「圈选并放大分析」，
按原图归一化坐标生成可移动的矩形标记，再发一次带干净局部图和定位副本的分析请求。不会在整图“看不清”时直接结束流程。
自动定位可能漏检或框错，提交前需检查，必要时重画并重新分析。相交的手作为一组，分开的手逐处修复。
移动、撤销或重画标记会解除旧诊断的关联，未被手动修改的旧诊断提示词恢复为通用要求。
修图仍需用户单独提交；任务快照保存诊断模型、服务、来源版本、诊断内容及所选区域，任务 prompt 保存用户实际提交的要求。
圈选诊断额外绑定标记摘要和编辑方式，避免将旧诊断误用于新标记。当前未接入草图结构控制或自动修后验收。

SQLite 包含 PRD 第 11 章的全部八类实体，每次操作单独打开连接，启用 WAL
及外键。项目阶段和批次状态均在读取时计算，不存入数据库。

默认模型和批量参考模式保存在独立的 `app_settings` 键值表中，初始化旧数据库时以
`INSERT OR IGNORE` 写入，不覆盖已保存的设置；旧数据库的批量参考模式只迁移一次。
每个新任务的模型写在
`model_config_snapshot`；重试复制原任务快照，所以默认模型变更不会改变已创建
任务或重试任务使用的模型。历史任务若快照没有 `model`，接口中的 `Task.model`
与 `VersionRef.model` 返回 `null`；调度器执行这类任务时使用当时的默认模型。

调度器使用事务领取等待任务，领取成功后才调用生成器。接口创建或继续任务
会立即唤醒调度器；轮询只用于补充发现数据库中的任务。生成器及文件写入通过
`asyncio.to_thread` 执行。图片先写入临时目录、刷新、同步到磁盘，再原子移动
到正式目录；随后在一个事务内保存图片记录和新版本、更新当前位置并完成任务。

只有确定请求尚未发出的 `not_sent` 错误会自动重试，最多两次。结果不明的
请求保持 `interrupted`，必须由用户主动重试。鉴权、余额或结果保存失败时，
同批等待任务转为 `held`；限流触发全局退避。手动重试创建新任务，保留原记录。
正常关闭会等待已提交请求完成。启动时，遗留运行任务转为 `interrupted`，
等待任务转为 `held`，并清理临时目录残留文件。

使用 `uvicorn --reload` 时，每次代码变更都会重启应用。若重启留下运行中的任务，
新进程会将它们标为 `interrupted`，不会自动重发；等待中的任务转为 `held`。
正常关闭若已等到调用完成，则该任务保持完成。真实付费生成期间应避免使用
`--reload`，以免频繁重启导致结果无法确认。

### 88API 错误分类

以下分类针对生成请求；图片下载发生在生成成功之后，其网络或 HTTP 失败均归为
`unknown_outcome`，防止下载错误触发新一轮付费生成。

| 条件 | 结果类型 | 处理 |
| --- | --- | --- |
| `ConnectError`（含 DNS 失败）、`ConnectTimeout` | `not_sent` | 确定未发送，可自动重试，最多两次 |
| `ReadTimeout`、`ReadError`、`WriteError`、`WriteTimeout`、协议错误及其他请求传输错误 | `unknown_outcome` | 标为 `interrupted`，不自动重发 |
| HTTP 401/403/402，或错误内容含 quota / balance / insufficient / 余额 / 配额 / 额度 / 欠费 | `auth_or_quota` | 当前任务失败，同批等待任务暂停，检查配置后继续剩余 |
| HTTP 429 | `rate_limited` | 全局退避；读取 `Retry-After` 秒数或 HTTP 日期，无有效值时使用现有退避规则 |
| HTTP 400/422，含审核拒绝 | `rejected` | 中文提示更换照片或稍后重试，不自动重发 |
| HTTP 502/504 | `unknown_outcome` | 中转服务失联，上游可能仍在生成并扣费；标为 `interrupted`，提示结果无法确认及重复生成可能额外扣费，不自动重发 |
| 其他 HTTP 5xx（如 500/503） | `rejected` | 中文提示模型服务暂时异常，不自动重发 |
| HTTP 200 但没有图片、JSON 无效或图片编码无效 | `rejected` | 中文提示模型没有返回图片，不自动重发 |
| 其他非成功 HTTP 状态 | `rejected` | 中文提示请求审核或参数无效，不自动重发 |

分类优先级：401/402/403 → 429 → 余额/配额错误内容 → 502/504 → 其他 HTTP 错误。
HTTP 200 中显式返回 `error` 且含余额/配额信息时，同样按 `auth_or_quota` 处理；
其他显式 `error` 按 `rejected` 处理。

## 验证环境说明

测试使用 `uvloop`，与 Linux 上 `uvicorn[standard]` 的默认事件循环一致。
提供的 Python 3.14 环境中，标准 asyncio 事件循环执行 AnyIO 跨线程唤醒时
出现停滞；使用 uvloop 可以完成测试，无需修改生产调度逻辑。

当前 Starlette 对已安装的 httpx 测试客户端发出弃用警告，测试仍可通过。
没有增加第三方依赖。执行环境禁止本机 TCP 连接，因此真实服务器能完成
启动与关闭，但本环境无法通过 TCP 请求健康接口；该限制不影响应用内接口测试。
