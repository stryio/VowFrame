# 局部编辑统一与素材参考图方案

> 状态：方案，未实施。写于 2026-11-29。
> 目标读者：下次接手实施的人（包括 AI 编程助手）。

## 一、背景与目标

局部编辑有三个入口，各自一套后端：

| 入口 | 接口 | 结果去向 |
| --- | --- | --- |
| 相册 / 工作台单张照片 | `POST /slots/{id}/regional-edit` | 新的照片版本 |
| 造型 / 妆容候选图 | `POST /styling/{table}/{id}/regional-edit` | 新的未选用候选 |
| 素材库（服饰、场景源图） | `POST /style-arts/sources/.../versions` | `style_source_versions` 新版本 |

本方案要做两件事，按顺序：

1. **统一局部编辑**：三个入口共用同一套输入处理和执行流程，结果去向保持各自不同。
2. **素材参考图**：参考图除了上传，还能从已有素材里选（当前项目选中的造型图、妆容图，素材库的服饰图），在素材上涂抹，后端裁出涂抹范围作为参考图。

已经完成（见 `docs/API.md`「提交局部编辑」）：相册和候选图两个入口支持可选的上传参考图（`reference` 字段），所有编辑方式都支持，最多 1 张。

## 二、已确认的产品决定

- 参考图最多 1 张。
- 涂抹后的裁剪方式：取涂抹范围的**外接矩形**，四周留约 10% 余量，发给模型的是干净裁剪图，不带红色涂抹。
- 可选作参考图的素材：当前项目里**选中的造型图和妆容图**，以及素材库里的**服饰图**。素材库的场景图、相册照片、上传原照这次不做。
- 快捷方式（修手、修脸、修服饰、胸花、捧花、头饰等）先不做，等局部编辑统一后再设计。长期方向是：局部编辑是引擎，快捷方式只是预设（标记从哪来、要求从哪来、参考图从哪来、是否有后处理）。

## 三、现状差异（统一前必读）

| 方面 | 素材库 | 相册 | 候选图 |
| --- | --- | --- | --- |
| 编辑方式 | 只有 `crop`，`markup` 必填 | crop、native、reference、text | 同相册 |
| 参考图 | 无 | 有 | 有 |
| 标记图存放 | `save_style_art_image`，路径存在 `annotation_path`，**不在 `image_assets`** | `image_assets`，id 在任务快照 `annotation_asset_id` | `image_assets`，id 在 `regional_edit_snapshot` |
| 原图来源 | `source_path` 绝对路径加 `source_version_id`（`original` 或版本表 id） | 当前版本的 `image_asset_id`，须等于 `current_version_id` | `image_asset_id`，须等于 `source_asset_id` |
| 请求记录 | `style_source_versions` 一行 | `generation_batches` 加 `generation_tasks` | 新候选行加 `regional_edit_snapshot` |
| 幂等 | `client_request_id` 唯一列加 `request_fingerprint` 列 | 批次的 `client_request_id`，指纹在任务快照 | 候选表 `client_request_id`，指纹在快照 |
| 占用检查 | 每个 `source_key` 同时只能有一个排队或运行中的编辑（唯一索引） | 照片上有排队、暂停、运行中任务则 409 `slot_busy` | 不检查 |
| 重试 / 取消 | 都没有，失败后重新提交 | 任务重试和取消接口 | 候选重试接口，等待或运行中不可删除 |
| 结果 | 新版本，用户要点「设为当前」 | 新版本并成为当前版本 | 新候选，用户点「选用」 |
| 执行 | `_execute_source_edit`（`task_manager.py` 约 331 行）直接调 `_crop_edit`，**不传参考图** | `_execute_face_fix` 到 `_regional_edit_image` | `_edit_candidate_region` 到 `_regional_edit_image` |

`_crop_edit` 本身已经支持 `reference` 参数；素材库只是没有传。

## 四、第 0 步：先修测试（独立于功能）

`backend/tests/test_regional_edit.py` 当前有 14 条失败，**根因在测试代码**：

- `conftest.py` 的 `ScriptedGenerator.generate_image` 每次调用都 `self.edits.append(edit)`，包括 `edit is None` 时追加 `None`。
- `test_regional_edit.py` 里的 `RegionalGenerator`、`CropGenerator` 又把同一个 `edits` 列表当作"只记录局部编辑"使用。
- 所以 `len(edits) == 1`、`not edits` 之类的断言全部对不上。产品代码没有错：crop 和 reference 方式本来就会以 `edit=None` 调用生成器。

修法（任选其一，推荐第一种）：

1. `ScriptedGenerator` 只在 `edit is not None` 时追加。
2. `RegionalGenerator` 换一个自己的列表名。
3. 在断言里过滤 `None`。

`backend/tests/test_api88.py` 另有 3 条失败（`test_read_error_file_log_is_redacted_and_create_app_does_not_duplicate_handlers`、`test_real_adapter_task_snapshot_health_and_logs_never_contain_key[bride|groom]`），原因不同，需要单独排查，不要和上面混在一起。

验收：`cd backend && .venv/bin/python -m pytest tests/test_regional_edit.py -q` 全部通过。注意：不要用 `git stash`、`git reset`、`git checkout` 来对比基线（见 `AGENTS.md` 第五节），工作区里有大量未提交的历史改动。

## 五、第 1 步：统一局部编辑

### 原则

**不合并数据库表。** 三个入口的结果去向是业务本来就不同的，硬合并会动到线上数据和大量读取它们的代码。只统一重复的那一半。

### 要统一的部分

1. **提交时的输入处理**：标记图、蒙版、参考图的读取、校验、保存。抽成一个共用函数，三个入口调用。现有的 `_regional_edit_inputs`、`_read_edit_reference` 已经是雏形。
2. **执行**：素材库改走 `_regional_edit_image`，不再直接调 `_crop_edit`。这样素材库自动得到全部 4 种方式和参考图。
3. **编辑方式**：素材库接口的 `method` 放开为 `crop`、`native`、`reference`、`text`，增加 `mask`、`reference` 字段。
4. **前端**：`RegionalEditDialog.tsx` 去掉所有 `material` 特殊判断：只显示裁剪（`material` 过滤方式，约 214 行）、禁用方式选择（约 556 行）、隐藏参考图（约 569 行）、`referenceFile && !material`（约 319 行）。

### 素材库需要的改动

- `style_source_versions` 表增加列：编辑方式（如 `method`）、参考图路径（如 `reference_path`，可空）。用 `ALTER TABLE ... ADD COLUMN`，写法参照 `db.py` 里已有的升级（如 `regional_edit_snapshot` 那一列），旧数据不受影响。
- 标记图和参考图继续存到 `style_art/` 目录（`save_style_art_image`），**不能**存进 `image_assets`，因为素材库不属于任何项目（`image_assets.project_id` 必填）。
- 整图方式（reference、text、native）需要宽高比参数。要加一个辅助函数：按原图尺寸挑最接近的 `SUPPORTED_RATIOS`。现有 `_source_aspect_ratio` 依赖拍摄任务，不能直接用。
- 幂等指纹加入方式和参考图哈希。
- 占用检查（每个 `source_key` 一个进行中编辑）保持不变。

### 这一步不做

素材库的重试和取消。它现在就没有，统一的是"怎么编辑"，不是"出错后怎么办"。

### 测试

- 素材库各编辑方式的接口测试（含参考图、幂等冲突、占用）。
- 回归：相册和候选图现有测试不变。
- 数据库升级测试：参考 `test_regional_edit.py` 里已有的 DB upgrade 用例。

## 六、第 2 步：后端——从已有素材选参考图并裁剪

### 参考图来源的区分

造型、妆容图是按项目存的 `image_assets`，有资源 id；服饰图是全局文件，只能用路径或链接定位。所以请求里加一个来源字段（命名待定，如 `reference_source`），取值例如：

- `asset:<image_assets.id>`：造型图、妆容图。必须校验该资源属于同一个项目（`image_assets.project_id`），且是当前选中的候选。
- `style_source:<style_id>/<room_id>/<outfit_id>/<kind>/<version_id>`：素材库服饰图。解析复用 `_style_source_context`、`_style_source_version_path`。

再加一个可选的 `reference_annotation`（PNG，带透明通道，尺寸等于该素材应用 EXIF 方向后的尺寸），表示在参考素材上的涂抹。不提供则整张图作为参考。

`reference`（上传）、`reference_source`（选素材）互斥，只能有一个。

### 裁剪在提交时完成

后端在提交时：

1. 解析素材文件，校验涂抹标记（沿用 `validate_annotation(..., 'crop')`）。
2. 取涂抹范围外接矩形，四周留约 10% 余量，限制在图内，裁出干净的图（不带红色）。
3. 把裁好的图当作**普通参考图**存成资源（`edit_reference_image`，素材库入口则存到 `style_art/`）。

好处：第 1 步之后的所有逻辑完全不用改。快照里仍然只记 `reference_asset_id`，重试、幂等、清理、提示词都沿用。幂等指纹用裁好的图的哈希，加上来源标识。

### 不要直接用 `crop_edit_inputs`

现有的 `crop_edit_inputs` 会放大到 1024 的正方形，上下文范围是标记的 2 倍（`CROP_CONTEXT=2.0`），用途是"编辑目标"，不是"参考图"。参考图要的是紧贴涂抹范围的矩形，需要新写一个小函数，例如 `crop_reference(path, annotation) -> bytes`，放在 `regional_edit.py`。外接矩形可以从标记图透明通道的 `getbbox()` 得到。

### 要定的细节（实施时决定）

- 余量比例 10% 是否合适，最小边长是否需要下限（涂抹范围过小时裁图过小，模型看不清）。
- 涂抹范围极小或为空时的报错（参考 `validate_annotation` 已有的"全透明 / 全不透明"拒绝规则）。
- 来源字段的最终命名，以及 `docs/API.md` 的描述。

### 测试

- 来源解析：造型、妆容、服饰三类，跨项目引用必须拒绝。
- 裁剪：外接矩形、余量、边界截断，输出不含红色。
- 与上传参考图互斥。
- 幂等：同一请求编号换了涂抹范围应返回 409。

## 七、第 3 步：前端

### 拆出涂抹组件

`RegionalEditDialog.tsx` 现有 593 行，涂抹逻辑和对话框状态缠在一起，没有导出。要在第二张图（参考素材）上再涂抹一次，必须先拆。

可复用的现有部分：

- `useImageViewport`（`useImageViewport.ts`）：独立，每张图实例化一个即可。
- `ImageZoomControls`（`ZoomableImage.tsx`）：独立，可直接用。
- `annotationBlob(size, strokes, kind)`、`drawStroke`、`Stroke` 等：在对话框文件里，需要导出或移动。

要新拆的：一个能接收 `{src, kind}`、暴露 `strokes`、`blob()`、撤销、清除的涂抹组件（名称待定，如 `PaintableImage`）。主编辑区和参考图区各用一次。

### 参考图区的三个来源

1. **上传**（已有）。
2. **选用造型 / 妆容**：列出当前项目里选中的造型图、妆容图（数据来自 `ProjectDetail.looks`、`style_looks`、`makeups`；现有 face fix 的参考图选择器 `GenerateDialog.tsx` 的 `referenceLooks` 可参考）。
3. **选用服饰**：列出素材库服饰图（`WorkspacePage.tsx` 约 1865 到 1880 行的服饰选择，`style.outfit_sources`）。

选中后可在素材图上涂抹（可选），涂抹范围随表单提交。没有涂抹就用整张图。

对话框目前拿不到项目数据，需要从调用处（相册、工作台、素材库）通过 props 传入，或在对话框里按项目 id 取。实施时再定。

### 界面验收

这是界面改动，按 `AGENTS.md` 第八节：不新增视觉测试，由 AI 运行页面检查并截图，用户验收。

## 八、风险与注意事项

- **工作区很脏。** `git status` 里有大量与本功能无关的未提交改动（`api88.py`、`rooms.py`、`schemas.py`、`docs/API.md` 等，以及 `output/` 下的图片）。不要用 `reset`、`checkout --`、`restore`、`stash`；提交时只加本功能涉及的文件，并先检查它们里面是否混有别人的改动（`api.py`、`task_manager.py`、`regional_edit.py`、`test_regional_edit.py` 里已经有本次参考图功能的改动，以及可能的其他历史改动）。
- **已知的小隐患。** `api88.py` 的"站点出图"判断（`gpt-image-2.6-sunburst`、3:2、2K、`len(references) == 2`）在"原生标记方式 + 参考图"时可能误触发，让质量参数用配置值而不是固定的 `medium`。组合很少见。实施时顺手把条件收紧为只在 `edit.kind == 'reference'` 且无额外参考图时生效，并补一个测试。
- **文档偏差。** 已知 `docs/API.md` 漏写了素材库接口和 `text` 方式，`provider` 写成 `88api|pptoken` 但代码还接受 `ark`。统一完成后要一并更新。
- **外部服务限制。** Seedream（Ark）不支持原生标记和蒙版，只能用 crop、reference、text 三种方式；所有区分模型能力的逻辑沿用 `NO_MARKUP_MODELS`。
- **不要提前做快捷方式。** 先把局部编辑统一，并有 2 到 3 个真实的预设需求之后，再从中抽共同点。

## 九、实施顺序和验收

| 步骤 | 内容 | 验收 |
| --- | --- | --- |
| 0 | 修测试里的记录冲突 | `test_regional_edit.py` 全部通过 |
| 1 | 统一局部编辑（含素材库并入） | 三个入口都支持 4 种方式和上传参考图；相册和候选图原有测试不变 |
| 2 | 后端选素材参考图并裁剪 | 新增接口测试通过 |
| 3 | 前端涂抹组件拆分和三来源参考图 | 页面实际操作，截图给用户验收 |

每一步完成后单独验收，再进入下一步。
