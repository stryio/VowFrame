# 淘宝商品图 · v7

参考三家同行（米乐、hanya、易天）的主图与详情页后重做。同行的共同做法：成片占满画面、原图头像对照、详情页先证明"像本人"、再给出"先出小样、不满意可退"的承诺。本版沿用 v6 的素材与风格目录，重做文案结构与版式。

## 已确认的经营规则（图与说明书只写这些）

- 先出 **1 张小样**；小样不满意，**全额退款**。
- 成片交付后**不支持退款**，但**可无限次修改**。
- 成片分辨率 **4K**，网盘发送；不含实物相册和冲印。
- 沿用 v6：交付后 30 天删除照片。图和说明书里不写具体交付天数。

不写：相似度百分比、服务对数、从业年限等无法核实的背书；不与其他产品做对比表。"相似"只用"高相似"的定性说法，并用原图与成片并排来证明。

## 文件

- `upload/main/`：5 张主图，800 × 800。
- `upload/detail/`：10 张详情图，750 × 1100，按序号上传。
- `upload/chat/`：客服图 3 张（4 步流程、照片要求、风格选择）。
- `商品说明书.pdf`、`商品说明书图片/`、`风格选择图.jpg`。
- `masters/`：高清 PNG；`source/`：脚本与可编辑 SVG；`preview/`：总览图与详情长图。

## 重新导出

```bash
backend/.venv/bin/python output/taobao/2026-11-28-v7/source/render.py         # 主图 + 详情图
backend/.venv/bin/python output/taobao/2026-11-28-v7/source/chat.py           # 客服图
backend/.venv/bin/python output/taobao/2026-11-28-v7/source/export_manual.py   # 说明书
```

## 素材（v7 全部重新生成）

- 原图：`assets/selfie_bride.jpg`、`assets/selfie_groom.jpg`，AI 生成的手机自拍质感头像（候选头像未入库，选定的两张在 `assets/`，提示词在 `avatars/*.txt`）。
- 成片：以两张头像为参考，每种风格按 `backend/app/reference_styles.py` 里的风格定义自行设计场景和服饰，保持同一对人。提示词在 `samples/prompts/`，入库版本在 `assets/`，手部修复前后对照在 `samples/fixed/`。
- 9 种风格（与现有产品一致，森系草坪已移除，新增夜景仪式）：法式复古、主纱系列、森系胶片、街拍故事、海岸海岛、喜嫁新中式、夜景仪式、花房、韩系清新。

## 主图

- `upload/main/`：5 张 1:1，800 × 800。1、3、5 为服务说明（自拍定制、原图对照、4K 与无限修改），2、4 为风格样片（夜景仪式、喜嫁新中式）。
- `upload/main34/`：5 张 3:4，900 × 1200，内容与 1:1 一一对应。

## 手部局部修复

成片如果手部有问题（手指粘连、多指少指、握物不自然），用 `source/fix_hands.py` 只修手部：

```bash
backend/.venv/bin/python output/taobao/2026-11-28-v7/source/fix_hands.py 图片 x0 y0 x1 y1 "哪里不对、应该怎样" 输出图片
```

脚本只裁出手部小块交给 Gemini 图像模型重画，再羽化贴回原图，脸、裙子、背景保持原像素。输出旁边会有一张 `_compare.jpg` 修复前后对照。已用于海岸海岛（牵手）、夜景仪式（握仙女棒）、韩系清新（拥抱时的手）三张，修复前后在 `samples/fixed/`。
