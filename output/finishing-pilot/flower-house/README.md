# 花房婚纱照后期试跑

## 看图结果

- 原片：项目内已有的花房双人近景，未叠加旧调色。原图的窗边黄绿偏抢眼，白纱已有可用纹理，两人的五官和表情不需要重绘。
- V1：以仓库现有 Ektar 调色为主，压低窗边高光；按位置微调额头、眼下、皮肤和蕾丝。全图和原尺寸局部检查发现唇色偏橙，婚纱压得略暗。
- V2：Ektar 混合量由 85% 调至 50%，加入 35% 的现有「清透冷调」效果。从原片重新计算，未在 V1 上叠加。放轻磨皮，进一步抑制左侧黄绿，局部给白纱提亮并减黄，对西装只轻提暗部。
- 复核：V2 白纱比 V1 亮，蕾丝纹样仍清楚，唇色相比 V1 更接近原片。两版均以原始 1536 × 2048 分辨率导出，嵌入 sRGB 色彩配置。未重绘五官或改变构图；原图高光若已没有纹理，调色也不能恢复它。

## 产物和复现

`v2.jpg` 是推荐成片。`comparison.jpg` 从左到右为原片、V1、V2；`faces-100pct.jpg` 与 `lace-100pct.jpg` 按同样顺序从上到下排列原尺寸局部。

从仓库根目录运行：

```bash
backend/.venv/bin/python -m output.finishing-pilot.flower-house.render v1
backend/.venv/bin/python -m output.finishing-pilot.flower-house.render v2
backend/.venv/bin/python -m output.finishing-pilot.flower-house.render compare
```

这是本地单图验证。调色可以复用现有预设，局部调整的位置是按这张图画的，不能直接套给其他成片。此次未改产品默认流程、原图或相册记录。
