# 森系草坪后期试跑

选用项目中未调色的双人半身成片。原图是晴天直射光，草地偏黄绿，新娘右肩和胸前立体花瓣较亮。参考仓库里的森系草坪照片，目标是让远处树林比草地更深，同时留住蓝天和日光感。

- V1：以深绿 Portra 为主，分别压低树林和前景草地，局部修整额头、眼下和白纱。原尺寸检查发现，白纱高光压得过重、最亮处又突然放开，花瓣亮边与暗纹的过渡变硬，草地也偏灰。
- V2：从原片重新处理。降低深绿预设强度，把更多压暗留给远处树林；减弱前景草地的降饱和与压暗。白纱改用更缓的高光过渡，最高处不突然放开。肩部反光单独压低，保留肤色、皮肤纹理和原有五官。
- V2 为推荐成片，已查看全图和原尺寸局部，并验证 JPEG 保持 1536 × 2048 像素且嵌入 sRGB 配置。本次仅验证一张，不修改相册、原图或默认流程。

从仓库根目录复现：

```bash
backend/.venv/bin/python -m output.finishing-pilot.garden-lawn.render v1
backend/.venv/bin/python -m output.finishing-pilot.garden-lawn.render v2
backend/.venv/bin/python -m output.finishing-pilot.garden-lawn.render compare
```
