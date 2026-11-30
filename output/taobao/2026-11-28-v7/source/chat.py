"""Images the shop sends in chat: how it works, photo requirements, and the style menu."""

from __future__ import annotations

import drawing as art
from render import GOLD_LIGHT, PINK, RED, prepare, style_grid

DARK = '#2A1F1C'
GREEN = '#2E7D4F'
BG = '#FBF6F1'
W = 1500


def centered(c, cx, cy, value, size, fill, weight=900):
    face = art.font(size, weight=weight)
    top, bottom = c.draw.textbbox((0, 0), value, font=face, anchor='lt')[1::2]
    c.text(cx, cy - (top + bottom) / 2, value, size, fill, weight=weight, align='center')


def header(c, title, line):
    c.rect(0, 0, W, 340, RED)
    centered(c, W / 2, 130, title, 100, art.WHITE)
    centered(c, W / 2, 250, line, 46, PINK, weight=500)


def note(c, y, value):
    c.rect(60, y, W - 120, 130, GOLD_LIGHT, radius=24)
    centered(c, W / 2, y + 65, value, 42, RED, weight=700)


def badge(c, cx, cy, r, value, fill=RED):
    c.circle(cx, cy, r, fill)
    centered(c, cx, cy, value, round(r * 1.2), art.WHITE)


def mark(c, cx, cy, ok):
    c.circle(cx, cy, 30, GREEN if ok else RED)
    d = c.draw
    if ok:
        d.line((cx - 14, cy + 1, cx - 3, cy + 13, cx + 15, cy - 11), fill=art.WHITE, width=8, joint='curve')
    else:
        d.line((cx - 12, cy - 12, cx + 12, cy + 12), fill=art.WHITE, width=8)
        d.line((cx - 12, cy + 12, cx + 12, cy - 12), fill=art.WHITE, width=8)


def flow():
    c = art.Canvas(W, 1640, BG)
    header(c, '4 步拍好婚纱照', '全程线上，不用到店')
    steps = [('选好下单', '按需要选择合适的套餐'), ('发照片，选风格', '每人一张近期正面照，说出喜欢的风格'),
             ('先收 1 张小样', '不满意，全额退款；满意，继续制作'), ('收 4K 成片', '网盘发送 4K 高清原图，可无限次修改')]
    for i, (title, text) in enumerate(steps):
        y = 410 + i * 300
        c.rect(60, y, W - 120, 260, art.WHITE, radius=28)
        badge(c, 200, y + 130, 80, str(i + 1))
        c.text(340, y + 52, title, 72, DARK, weight=900)
        c.text(344, y + 160, text, 44, art.MUTED, max_width=1080)
    c.save('chat', 1, 'flow', '下单流程')


def section(c, y, title, need, aside):
    """Numbered section heading with a 必须 / 建议 pill and a short muted aside on the right."""
    c.text(60, y, title, 56, DARK, weight=900)
    x = 60 + c.draw.textlength(title, font=art.font(56, weight=900)) + 24
    required = need == '必须'
    c.rect(x, y + 6, 120, 56, RED if required else GOLD_LIGHT, radius=28)
    centered(c, x + 60, y + 34, need, 34, art.WHITE if required else RED, weight=800)
    c.text(W - 60, y + 14, aside, 38, art.MUTED, weight=500, align='right')


def photo_card(c, key, x, y, height, label, photo_height, position=(.5, .2)):
    c.rect(x, y, 680, height, art.WHITE, radius=28)
    c.photo(key, x + 20, y + 20, 640, photo_height, position=position)
    centered(c, x + 340, y + 20 + photo_height + (height - 20 - photo_height) / 2, label, 46, DARK)


def photo_guide():
    """Good close-up examples, four short requirements with reasons, and five what-not-to-do examples."""
    c = art.Canvas(W, 2330, BG)
    header(c, '照片这样拍，成片更像你', '每人一张近期单人正面照，清晰自然')
    for key in ['selfie_bride', 'selfie_groom']:
        art.ASSETS[key] = art.BASE / 'assets' / (key + '.jpg')
    section(c, 390, '这样拍', '建议', '每人一张')
    photo_card(c, 'selfie_bride', 60, 490, 720, '新娘 · 近照', 580, position=(.5, 0))
    photo_card(c, 'selfie_groom', 760, 490, 720, '新郎 · 近照', 580)
    section(c, 1270, '4 点都做到', '请注意', '照片偏一点，成片会偏更多')
    requirements = [('正脸看镜头，头摆正', '不侧头、歪头、低头、抬头，否则脸型会被画错'),
                    ('表情自然放松', '平静或微笑即可；大笑、闭眼会改变眼形脸型，被当成你的长相'),
                    ('光线均匀明亮', '白天面朝窗户；阴影、逆光、偏黄会改变肤色和轮廓，成片更偏'),
                    ('五官完整，不美颜', '不遮挡五官；美颜已改过脸，再画一遍，误差会越叠越大')]
    for i, (text, reason) in enumerate(requirements):
        y = 1370 + i * 150
        c.rect(60, y, W - 120, 130, art.WHITE, radius=24)
        mark(c, 140, y + 65, True)
        c.text(200, y + 18, text, 44, DARK, weight=800, max_width=1180)
        c.text(200, y + 78, reason, 32, art.MUTED, max_width=1180)
    note(c, 2030, '手机与眼睛同高，一臂距离拍，不要贴近广角自拍')
    c.text(W / 2, 2220, '发送时请勾选「原图」，照片更清晰', 40, art.MUTED, align='center')
    c.save('chat', 2, 'photo_guide', '照片要求')


def style_menu():
    c = art.Canvas(W, 2120, BG)
    header(c, '选好风格，告诉客服', '比如：法式复古、森系胶片、韩系清新')
    style_grid(c, 60, 400, W - 120, 400, 80, 24, 38)
    note(c, 1930, '想要别的场景、服饰？联系客服定制')
    c.save('chat', 3, 'style_menu', '风格选择')


if __name__ == '__main__':
    prepare()
    flow()
    photo_guide()
    style_menu()
    print([e['file'] for e in art.MANIFEST])
