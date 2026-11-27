"""AI director validation and mock behavior tests."""

import re
from pathlib import Path

import pytest

from app.director import FORBIDDEN_WORDS, SHOT_SIZES, SYSTEM_PROMPT, MockDirector, Moment, _shot_requirement, _user_prompt, validate_moment, validate_moments
from app.director import close_shot_minimum
from app.prompts import RETIRED_STYLE_IDS, STYLE_BY_ID, STYLES, director_scene_text
from conftest import create_project, preview_batch, wait_batch
from app.db import Database


def test_director_user_prompt_lists_every_variant_matching_section_7_2():
    # cinematic_light is retired (V7.23), so its shooting direction no longer reaches the director.
    scene = director_scene_text('cinematic_light', single_variant=False)
    facings = {'bride': ('front', 'left', 'right_full'), 'groom': ('front',)}
    assert _user_prompt('高级光影', scene, 8, _shot_requirement(8), ['海边踏浪回眸', '沙滩并肩漫步'], facings) == (
        '风格：高级光影\n'
        '服装（摄影团队已确定）：新娘穿缎面婚纱，新郎穿黑色西装。妆容方向：有光泽的底妆，深棕色眼影，浓郁的玫瑰红唇，经得起强烈的明暗光。\n'
        '视觉语言（摄影团队已确定）：光和影是画面的主角：方向明确的光在墙面、地面和两人的衣服上形成清晰的明暗结构或投影图案，两人的面部处在光的亮处，均匀明亮、五官清晰；整组照片都在同一个空旷的室内空间里拍摄：白色的墙面、浅灰色的水泥地面，房间里几乎没有家具；背景简洁，颜色服务于光影；灯具等光源本身不出现在画面里。\n'
        '场景变体（每个镜头选其中一个，把编号填在 scene；以一个主场景为主，少量相邻场景补充，光色和空间关系连贯）：\n'
        '1. 窗格投影：上午的硬质阳光从房间一侧的窗户射入，在白色墙面、水泥地面和两人的衣服上投出清晰的窗格影子。\n'
        '2. 百叶窗条纹：阳光穿过房间一侧的百叶窗，在白色墙面、水泥地面和两人的衣服上落下斜向的条纹光影。\n'
        '3. 树影墙：阳光从一扇大窗照进房间，窗外树枝和树叶的影子投在白色墙面、水泥地面和两人的衣服上。\n'
        '4. 暗调单光：房间的光线压暗，只有侧前方一扇窗透进一束柔光，让人物从暗部中浮现，身后的墙面和地面逐渐沉入暗部。\n'
        '5. 色彩墙侧光：房间里刷成雾蓝色的一面墙，一束侧光从画面一侧掠过墙面和水泥地面，形成由亮到暗的渐变。\n'
        '需要的镜头数量：8\n'
        '景别要求：' + _shot_requirement(8) + '\n'
        '已拍过的镜头（不要重复）：海边踏浪回眸、沙滩并肩漫步\n'
        '可用的面部朝向（面部清晰的镜头只能用这些）：新娘：front（正面）、left（朝左半侧脸）、right_full（朝右正侧面）；新郎：front（正面）\n\n'
        '请输出 JSON：{"moments": [{"title": "2～12 个汉字的标题", "scene": 所选场景的编号, "faces_clear": true | false, "shot_size": "full | three_quarter | half | close", '
        '"orientation": "portrait | landscape", "bride_facing": "front | left | right | left_full | right_full", '
        '"groom_facing": "front | left | right | left_full | right_full", "text": "完整的镜头描述，以句号结尾"}]}\n'
        'scene 是数字，只有一个场景时填 1。faces_clear：两人面部清晰可见时为 true，背影、剪影、人物很小或被遮挡的氛围镜头为 false。shot_size 含义：full 全身，three_quarter 七分身，half 半身，close 近景。'
        'orientation 含义：portrait 竖版，landscape 横版。'
        'facing 按画面所见判断，left/right 是脸朝画面左侧/右侧的半侧脸，left_full/right_full 是正侧面；'
        'left/right 时 text 里写「新娘的脸朝画面左侧」这样的一句，left_full/right_full 时写「新娘的脸朝画面左侧，正侧面」，方向与 facing 一致。'
    )


def test_preview_reference_mode_keeps_director_in_the_first_variant():
    assert director_scene_text('cinematic_light', single_variant=True) == (
        '服装（摄影团队已确定）：新娘穿缎面婚纱，新郎穿黑色西装。妆容方向：有光泽的底妆，深棕色眼影，浓郁的玫瑰红唇，经得起强烈的明暗光。\n'
        '视觉语言（摄影团队已确定）：光和影是画面的主角：方向明确的光在墙面、地面和两人的衣服上形成清晰的明暗结构或投影图案，两人的面部处在光的亮处，均匀明亮、五官清晰；整组照片都在同一个空旷的室内空间里拍摄：白色的墙面、浅灰色的水泥地面，房间里几乎没有家具；背景简洁，颜色服务于光影；灯具等光源本身不出现在画面里。\n'
        '场景（所有镜头都在这个场景里，scene 填 1）：上午的硬质阳光从房间一侧的窗户射入，在白色墙面、水泥地面和两人的衣服上投出清晰的窗格影子。'
    )


def test_style_direction_reaches_the_director_in_both_reference_modes():
    for style in STYLES:
        for single_variant in (False, True):
            text = director_scene_text(style['id'], single_variant=single_variant)
            if style['id'] in RETIRED_STYLE_IDS:
                assert '拍摄方向（摄影团队已确定）' not in text
            else:
                assert '拍摄方向（摄影团队已确定）：' + style['shooting'] in text
            assert '整组尽量用到不同的变体' not in text
            if single_variant:
                assert 'scene 填 1' in text and '场景变体（' not in text


def test_text_has_no_character_limit_but_must_end_with_full_stop():
    assert validate_moment(Moment('窗边转圈', 'full', '镜' * 1000 + '。', 'portrait')) == []
    assert any('以“。”结尾' in problem for problem in validate_moment(Moment('窗边转圈', 'full', '镜' * 1000, 'portrait')))


def test_director_output_adds_missing_terminal_punctuation_and_allows_neutral_skin_lighting():
    from app.director import _parse_moments

    parsed = _parse_moments({'moments': [{
        'title': '窗边肖像', 'shot_size': 'half', 'text': '柔和侧光落在皮肤上', 'orientation': 'portrait',
        'bride_facing': 'front', 'groom_facing': 'front', 'scene': 1, 'faces_clear': True,
    }]})[0]
    assert parsed.text == '柔和侧光落在皮肤上。'
    assert validate_moment(parsed) == []


def test_director_output_replaces_any_terminal_punctuation_with_period():
    from app.director import _parse_moments

    endings = ['两人相视而笑！', '两人相视而笑？', '两人相视而笑.', '两人相视而笑!', '两人相视而笑。 \n', '两人相视而笑。。']
    parsed = _parse_moments({'moments': [{
        'title': '窗边肖像', 'shot_size': 'half', 'text': text, 'orientation': 'portrait',
        'bride_facing': 'front', 'groom_facing': 'front', 'scene': 1, 'faces_clear': True,
    } for text in endings]})
    assert [moment.text for moment in parsed] == ['两人相视而笑。'] * len(endings)
    assert all(validate_moment(moment) == [] for moment in parsed)


def test_mock_director_covers_shots_and_avoids_titles():
    director = MockDirector()
    moments = director.write_moments('海边日落', '海边沙滩。', 8, _shot_requirement(8), ['牵手踏浪'], scene_count=3)
    assert len(moments) == 8
    assert {item.shot_size for item in moments} == {'full', 'three_quarter', 'half', 'close'}
    assert len({item.title for item in moments}) == 8
    assert all(not any(word in item.text for word in FORBIDDEN_WORDS) for item in moments)
    assert {item.scene for item in moments} == {1, 2, 3}


def test_director_output_must_state_each_side_facing_in_the_text():
    stated = Moment('相视浅笑', 'half', '两人面对面站着，新娘的脸朝画面右侧，新郎的脸朝画面左侧。', 'portrait', 'right', 'left', 1)
    assert validate_moments([stated], scene_count=1) == []
    swapped = Moment('相视浅笑', 'half', '两人面对面站着，新娘的脸朝画面左侧，新郎的脸朝画面左侧。', 'portrait', 'right', 'left', 1)
    assert any('bride_facing 是 right' in problem for problem in validate_moments([swapped], scene_count=1))
    unstated = Moment('相视浅笑', 'half', '两人面对面站着，相视浅笑。', 'portrait', 'right', 'front', 1)
    assert any('新娘的脸朝画面右侧' in problem for problem in validate_moments([unstated], scene_count=1))
    front = Moment('相视浅笑', 'half', '新娘的脸朝画面右侧，两人相视浅笑。', 'portrait', 'front', 'front', 1)
    assert any('bride_facing 是 front' in problem for problem in validate_moments([front], scene_count=1))
    # A user may change facing by hand without rewriting the text.
    assert validate_moment(unstated) == []


def test_director_output_needs_a_scene_in_range():
    moment = Moment('窗边转圈', 'full', '两人看向镜头。', 'portrait', 'front', 'front', 3)
    assert validate_moments([moment], scene_count=3) == []
    for scene in (None, 0, 4, True, '2'):
        bad = Moment('窗边转圈', 'full', '两人看向镜头。', 'portrait', 'front', 'front', scene)
        assert any('scene' in problem for problem in validate_moments([bad], scene_count=3))
    # Drafts written before V3.34 have no scene.
    assert validate_moment(Moment('窗边转圈', 'full', '两人看向镜头。', 'portrait')) == []


def test_mock_rewrite_keeps_the_facing_its_text_states():
    text = '65mm 镜头，半身。新娘的脸朝画面右侧，新郎看向镜头。'
    moment = MockDirector().rewrite_shot('海边日落', '海边沙滩。', text, 'close', 'portrait')
    assert (moment.bride_facing, moment.groom_facing) == ('right', 'front')


def test_validation_requires_a_known_orientation():
    assert any('orientation' in problem for problem in validate_moment(Moment('窗边转圈', 'full', '两人看向镜头。', None)))
    assert any('orientation 必须为 portrait' in problem for problem in
               validate_moment(Moment('窗边转圈', 'full', '两人看向镜头。', 'landscape'), target_orientation='portrait'))


def test_validation_requires_valid_facing_values():
    problems = validate_moment(Moment('窗边转圈', 'full', '两人看向镜头。', 'portrait', 'diagonal', 'front'))
    assert any('bride_facing' in problem for problem in problems)


def test_validation_checks_forbidden_words():
    invalid = Moment('口罩', 'half', '新郎戴着口罩看向镜头。', 'portrait')
    problems = validate_moment(invalid)
    assert any('禁用词' in problem for problem in problems)


def test_validation_allows_eight_moments_with_the_same_shot_size():
    moments = [Moment(f'动作{i}', 'full', '两人一起看向镜头。', 'portrait') for i in range(8)]
    assert validate_moments(moments, count=8) == []


def test_city_story_plans_half_full_body_and_looks_into_the_lens():
    """V7.281 (user: 总结下参考照\\街拍 的规律 … 优化我们的ai导演): the 38 single references are about half full-body,
    a quarter 七分身, a quarter half or close, and mostly look into the lens."""
    from app.director import LENS_GAZE
    style = STYLE_BY_ID['city_story']
    requirement = _shot_requirement(8, lens_gaze=style['lens_gaze'], full_share=style['full_share'], unbounded=True)
    assert '景别分配：全身 4 张、七分身 2 张、半身 1 张、近景 1 张（半身和近景至少 2 张）；' in requirement
    assert LENS_GAZE in requirement
    assert '全身约占一半' in style['shooting'] and '半身和近景约占四成' not in style['shooting']
    assert '亲吻' not in style['shooting']


def test_shot_requirement_matches_section_7_2():
    assert _shot_requirement(1) == '不限，选择最适合这个场景的景别和机位。'
    doc = (Path(__file__).resolve().parents[2] / 'docs' / 'prompts.md').read_text()
    assert _shot_requirement(12) == re.search(r'12 张时的原文：\n\n```text\n(.*?)\n```', doc, re.S).group(1)


@pytest.mark.parametrize(('count', 'distribution', 'minimum'), [
    (3, '全身 2 张、七分身 1 张、半身或近景 0 张', 0),
    (4, '全身 2 张、七分身 1 张、半身或近景 1 张', 1),
    (5, '全身 3 张、七分身 1 张、半身或近景 1 张', 1),
    (8, '全身 4 张、七分身 2 张、半身 1 张、近景 1 张', 2),
    (12, '全身 6 张、七分身 3 张、半身 1 张、近景 2 张', 3),
    (20, '全身 10 张、七分身 5 张、半身 2 张、近景 3 张', 5),
])
def test_korean_fresh_plans_half_full_body(count, distribution, minimum):
    requirement = _shot_requirement(count, full_share=STYLE_BY_ID['korean_fresh']['full_share'])
    assert f'景别分配：{distribution}（半身和近景至少 {minimum} 张）；' in requirement
    assert close_shot_minimum(requirement) == minimum


def test_korean_fresh_does_not_cap_the_flowers_in_front():
    style = STYLE_BY_ID['korean_fresh']
    assert style['foreground_flowers']
    kwargs = dict(lens_gaze=style['lens_gaze'], full_share=style['full_share'])
    plain = _shot_requirement(8, **kwargs)
    tuned = _shot_requirement(8, foreground_flowers=True, **kwargs)
    assert '前景最多 1 张' in plain and '互动 5 张' in plain
    assert '前景最多' not in tuned and '前景的花丛是布景的一部分' in tuned


@pytest.mark.parametrize('count, distribution, minimum', [
    (5, '全身 3 张、七分身 1 张、半身 1 张，不拍近景', 1),
    (8, '全身 4 张、七分身 2 张、半身 2 张，不拍近景', 2),
    (12, '全身 6 张、七分身 3 张、半身 3 张，不拍近景', 3),
])
def test_minimal_bridal_plans_no_close_shot(count, distribution, minimum):
    """V7.282 (user: 总结下参考照-按场景\\主纱 的规律 … 优化我们的ai导演): the 31 single references are about half full
    length and have no close shot; the half-body shots take the whole rest."""
    style = STYLE_BY_ID['minimal_bridal']
    requirement = _shot_requirement(count, full_share=style['full_share'], close_share=style['close_share'])
    assert f'景别分配：{distribution}（半身和近景至少 {minimum} 张）；' in requirement
    assert '近景 ' not in requirement and close_shot_minimum(requirement) == minimum


@pytest.mark.parametrize('count, distribution, minimum', [
    (4, '全身 3 张、七分身 1 张，不拍半身和近景', 0),
    (8, '全身 5 张、七分身 2 张、半身 1 张，不拍近景（半身和近景至少 1 张）', 1),
    (12, '全身 8 张、七分身 3 张、半身 1 张，不拍近景（半身和近景至少 1 张）', 1),
])
def test_french_couture_plans_mostly_full_body(count, distribution, minimum):
    """V7.283 (user: 总结下参考照-按场景\\法式复古 的规律 … 优化我们的ai导演): the 44 single references are about
    seven tenths full length, a few half-body shots and no close shot."""
    style = STYLE_BY_ID['french_couture']
    requirement = _shot_requirement(count, full_share=style['full_share'], close_share=style['close_share'])
    assert f'景别分配：{distribution}；' in requirement
    assert '近景 ' not in requirement and close_shot_minimum(requirement) == minimum


def test_flower_house_plans_half_full_body_and_looks_into_the_lens():
    """V7.284 (user: 总结下参考照-按场景\\花房 的规律 … 优化我们的ai导演): about 55 frames of singles and collages are
    58% full, 27% 七分身 and 15% half or close; two thirds look into the lens; a third have floor flowers in front."""
    from app.director import LENS_GAZE
    style = STYLE_BY_ID['flower_house']
    requirement = _shot_requirement(8, lens_gaze=style['lens_gaze'], full_share=style['full_share'],
                                    close_share=style['close_share'], foreground_flowers=style['foreground_flowers'])
    assert '景别分配：全身 4 张、七分身 2 张、半身 2 张，不拍近景（半身和近景至少 2 张）；' in requirement
    assert LENS_GAZE in requirement and '前景最多' not in requirement
    assert '新郎坐在木凳或椅子上' in style['shooting'] and '一坐一站的合影也是平视' in style['shooting']
    assert not [word for word in ('额头相抵', '别上一朵花', '避免两人并排站') if word in style['shooting']]


def test_seaside_plans_half_full_body_and_keeps_the_couple_apart():
    """V7.285 (user: 总结下参考照-按场景\\海岛海岸 的规律 … 优化我们的ai导演): the 46 singles are 85% full, the 18
    collages about half; a fifth of the singles keep the couple a few steps apart, which the old text never said."""
    style = STYLE_BY_ID['seaside_sunset']
    requirement = _shot_requirement(8, full_share=style['full_share'], close_share=style.get('close_share'))
    assert '景别分配：全身 4 张、七分身 2 张、半身 1 张、近景 1 张（半身和近景至少 2 张）；' in requirement
    assert '两人拉开一两步到几步的距离' in style['shooting'] and '太阳落在两人之间的空隙里' in style['shooting']
    assert '全身约占四分之三' not in style['shooting']


def test_single_area_rooms_give_the_director_their_plays_except_for_welcome_shots():
    """V7.286 (user: 单区域房间也把 play 写进去，迎宾照照旧不写): a room of one area, or a set kept to the sample's
    area, used to leave its plays out of the scene block. V7.288 (user: 依据参考，可以挑也可以给出自己的创意): the
    plays and the shooting direction's actions are examples the director may use, change or go beyond."""
    from app.rooms import get_room
    play = get_room('seaside_sunset', 'rocky_coast').areas[0].play
    album = director_scene_text('seaside_sunset', single_variant=False, room='rocky_coast')
    welcome = director_scene_text('seaside_sunset', single_variant=False, room='rocky_coast', welcome=True)
    assert f'参考互动（可用、可改编，也可以自己设计）：{play}' in album and '参考互动' not in welcome
    assert '不是清单' in SYSTEM_PROMPT and '也可以按本风格的情绪和所选场景设计新的动作' in SYSTEM_PROMPT
    first = get_room('french_couture', 'piano_corner').areas
    single = director_scene_text('french_couture', single_variant=True, room='piano_corner')
    assert f'参考互动（可用、可改编，也可以自己设计）：{first[0].play}' in single and first[1].play not in single


def test_another_style_keeps_the_default_shot_size_plan():
    requirement = _shot_requirement(8, full_share=STYLE_BY_ID['forest_film'].get('full_share'))
    assert '景别分配：全身 3 张、七分身 2 张、半身 2 张、近景 1 张（半身和近景至少 3 张）；' in requirement
    assert close_shot_minimum(requirement) == 3


def test_wedding_set_composition_scales_with_the_count():
    # (standard, interaction, costume); V7.275 removed the back-view quota
    for count, (standard, interaction, costume) in {4: (1, 3, 0), 8: (2, 5, 1), 12: (3, 7, 2), 20: (4, 13, 3)}.items():
        text = _shot_requirement(count)
        assert f'标准照 {standard} 张' in text and f'互动 {interaction} 张' in text
        assert (f'婚纱表现 {costume} 张' in text) == bool(costume)
        assert '氛围镜头' not in text


def test_style_scene_text_has_no_lens_frame_or_separate_face_light_terms():
    assert all('mm 镜头' not in style['scene_prompt'] for style in STYLES)
    assert all('占画面' not in style['scene_prompt'] for style in STYLES)
    assert all('照亮两人面部' not in style['scene_prompt'] for style in STYLES)
    assert all('照亮两人的面部' not in style['scene_prompt'] for style in STYLES)


def test_draft_and_photo_batch_store_moments(app_factory, monkeypatch):
    # V7.73: every style in use has sets; the scene variants are checked on one without them.
    from app import rooms
    monkeypatch.setitem(rooms.STYLE_ROOMS, 'city_story', ())
    with app_factory(concurrency=1) as (client, _app):
        project = create_project(client)
        preview = preview_batch(client, project['id'], style_ids=['city_story'])
        wait_batch(client, preview['id'])
        slot = client.get(f"/api/projects/{project['id']}").json()['previews'][0]
        draft = client.post(f"/api/projects/{project['id']}/moment-drafts", json={
            'preview_slot_id': slot['id'], 'count': 4,
        })
        assert draft.status_code == 201, draft.text
        batch = client.post(f"/api/projects/{project['id']}/photo-batches", json={
            'client_request_id': 'director-batch', 'draft_id': draft.json()['id'],
        })
        assert batch.status_code == 201, batch.text
        wait_batch(client, batch.json()['id'])
        detail = client.get(f"/api/projects/{project['id']}").json()
        photos = [photo for photo in detail['photos'] if photo['batch_id'] == batch.json()['id']]
        assert len(photos) == 4
        assert all(photo['pose_id'] is None and photo['shot_size'] for photo in photos)
        tasks = client.get('/api/tasks', params={'batch_id': batch.json()['id']}).json()
        assert all(task['moment_title'] and task['moment_shot_size'] for task in tasks)
        assert all(task['prompt'].split('\n\n')[3].startswith('镜头：') for task in tasks)
        variants = next(style['variants'] for style in STYLES if style['id'] == 'city_story')
        scenes = [moment['scene'] for moment in draft.json()['moments']]
        assert sorted(task['prompt'].split('\n\n')[2].rsplit('场景：', 1)[1] for task in tasks) == \
            sorted(f'「{variants[scene - 1][0]}」。具体布光以「镜头」段为准。' for scene in scenes)


def test_generation_task_migration_adds_moment_columns_and_change_shot(tmp_path):
    database = Database(tmp_path / 'legacy.db')
    database.initialize()
    with database.connect(write=True) as conn:
        conn.execute('PRAGMA foreign_keys=OFF')
        conn.execute('ALTER TABLE generation_tasks RENAME TO generation_tasks_current')
        conn.execute('''CREATE TABLE generation_tasks (
            id TEXT PRIMARY KEY, project_id TEXT NOT NULL, batch_id TEXT NOT NULL, target_slot_id TEXT NOT NULL,
            status TEXT NOT NULL, reference_image_ids TEXT NOT NULL, style_id TEXT NOT NULL, pose_id TEXT,
            prompt TEXT NOT NULL, model_config_snapshot TEXT NOT NULL, provider_task_id TEXT, output_asset_id TEXT,
            error_code TEXT, error_message TEXT, auto_retry_count INTEGER NOT NULL DEFAULT 0,
            retry_of_task_id TEXT, regenerate_mode TEXT CHECK(regenerate_mode IS NULL OR regenerate_mode IN ('same','identity_boost','change_pose')),
            created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT)''')
        conn.execute('''INSERT INTO generation_tasks SELECT id,project_id,batch_id,target_slot_id,status,reference_image_ids,
            style_id,pose_id,prompt,model_config_snapshot,provider_task_id,output_asset_id,error_code,error_message,
            auto_retry_count,retry_of_task_id,regenerate_mode,created_at,started_at,finished_at
            FROM generation_tasks_current''')
        conn.execute('DROP TABLE generation_tasks_current')
    database.initialize()
    with database.connect() as conn:
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(generation_tasks)')}
        sql = conn.execute("SELECT sql FROM sqlite_master WHERE name='generation_tasks'").fetchone()['sql']
    assert {'moment_title', 'moment_shot_size'} <= columns
    assert 'change_shot' in sql


def test_director_setting_persists_and_draft_is_single_use(app_factory):
    with app_factory(concurrency=1) as (client, _app):
        assert client.patch('/api/settings', json={'director_model': 'director-test'}).json()['director_model'] == 'director-test'
        project = create_project(client)
        preview = preview_batch(client, project['id'], style_ids=['seaside_sunset'])
        wait_batch(client, preview['id'])
        slot = client.get(f"/api/projects/{project['id']}").json()['previews'][0]
        draft = client.post(f"/api/projects/{project['id']}/moment-drafts", json={'preview_slot_id': slot['id'], 'count': 4}).json()
        batch = client.post(f"/api/projects/{project['id']}/photo-batches", json={'client_request_id': 'once', 'draft_id': draft['id']})
        assert batch.status_code == 201
        reused = client.post(f"/api/projects/{project['id']}/photo-batches", json={'client_request_id': 'twice', 'draft_id': draft['id']})
        assert reused.status_code == 409 and reused.json()['detail']['code'] == 'draft_used'


def test_change_shot_creates_director_version(app_factory):
    with app_factory(concurrency=1) as (client, _app):
        project = create_project(client)
        preview = preview_batch(client, project['id'], style_ids=['seaside_sunset'])
        wait_batch(client, preview['id'])
        slot = client.get(f"/api/projects/{project['id']}").json()['previews'][0]
        draft = client.post(f"/api/projects/{project['id']}/moment-drafts", json={'preview_slot_id': slot['id'], 'count': 4}).json()
        batch = client.post(f"/api/projects/{project['id']}/photo-batches", json={'client_request_id': 'shoot', 'draft_id': draft['id']}).json()
        wait_batch(client, batch['id'])
        photo = client.get(f"/api/projects/{project['id']}").json()['photos'][0]
        target = next(size for size in SHOT_SIZES if size != photo['shot_size'])
        changed = client.post(f"/api/slots/{photo['id']}/change-shot", json={'client_request_id': 'shot-change', 'shot_size': target})
        assert changed.status_code == 201, changed.text
        wait_batch(client, changed.json()['id'])
        task = client.get('/api/tasks', params={'batch_id': changed.json()['id']}).json()[0]
        assert task['moment_shot_size'] == target
        assert client.get(f"/api/slots/{photo['id']}/versions").json()[0]['regenerate_mode'] == 'change_shot'


def test_system_prompt_matches_docs_and_no_longer_offers_detail_shots():
    from app.prompts import LIGHTING_RULES

    doc = (Path(__file__).resolve().parents[2] / 'docs' / 'prompts.md').read_text()
    assert re.search(r'### 7\.1 系统提示词\n\n```text\n(.*?)\n```', doc, re.S).group(1) == SYSTEM_PROMPT
    assert 'detail' not in SHOT_SIZES and '局部特写' not in SYSTEM_PROMPT
    assert LIGHTING_RULES in SYSTEM_PROMPT


def test_the_director_uses_the_styles_emotion_without_a_shared_smile_quota():
    from app.director import SYSTEM_PROMPT, _shot_requirement
    assert '情绪以「拍摄方向」为准' in SYSTEM_PROMPT and '不统一安排露齿笑或大笑的比例' in SYSTEM_PROMPT
    assert '约一半安排自然露齿笑' not in SYSTEM_PROMPT
    assert '可以描写笑容、视线、头部朝向和表情变化' in SYSTEM_PROMPT
    assert '抓拍要写出动作进行到哪一刻' in SYSTEM_PROMPT
    standard = _shot_requirement(12)
    assert '标准照 3 张：两人一起看向镜头' in standard and '表情符合本风格的拍摄方向' in standard
    assert '不强制拥抱、奔跑或转圈' in standard and '以一个主场景为主' in standard


def test_welcome_moments_must_be_portrait_full_or_three_quarter_with_clear_faces():
    # V7.122: a welcome-board shot; the album rules stay as they were.
    from app.director import welcome_shot_requirement
    moment = Moment('门口挥手', 'half', '50mm 镜头，平视，半身。两人朝镜头挥手。', 'landscape', 'front', 'front', 1, False)
    assert validate_moment(moment) == []
    problems = validate_moment(moment, welcome=True)
    assert any('shot_size' in item for item in problems)
    assert any('portrait' in item for item in problems)
    assert any('faces_clear' in item for item in problems)
    good = Moment('门口挥手', 'full', '50mm 镜头，平视，全身。两人朝镜头挥手。', 'portrait', 'front', 'front', 1, True)
    assert validate_moment(good, welcome=True) == []
    assert '迎宾照' in welcome_shot_requirement(8) and '至少 6 张' in welcome_shot_requirement(8)


def test_welcome_scene_text_replaces_the_shooting_direction_and_drops_area_plays():
    from app.prompts import WELCOME_SHOOTING, STYLE_BY_ID
    album = director_scene_text('chinese_celebration', single_variant=False, room='red_light')
    welcome = director_scene_text('chinese_celebration', single_variant=False, room='red_light', welcome=True)
    assert STYLE_BY_ID['chinese_celebration']['shooting'] in album
    assert '拍摄方向（摄影团队已确定）：' + WELCOME_SHOOTING in welcome
    assert STYLE_BY_ID['chinese_celebration']['shooting'] not in welcome
    assert '视觉语言（摄影团队已确定）' not in welcome
    assert '场景（' in welcome
    multi = director_scene_text('french_couture', single_variant=False, room='green_wall', welcome=True)
    assert '参考互动' not in multi
    assert '参考互动' in director_scene_text('french_couture', single_variant=False, room='green_wall')


def test_room_director_gets_area_lighting_notes_and_prioritizes_the_scene_image():
    from app.prompts import STYLE_BY_ID
    from app.rooms import room_area
    area = room_area('flower_house', 'sunlit_piano', 1)
    text = director_scene_text('flower_house', single_variant=True, room='sunlit_piano')
    assert area.text in text
    assert '布光资料：' + area.light in text
    assert STYLE_BY_ID['flower_house']['look'] not in text
    assert '光线以实景图为准' in text
    assert '优先依据实景图可见的效果，结合视觉语言和区域布光资料' in SYSTEM_PROMPT
    assert '整体冷暖和反差，以及本镜头实际可见的环境配色与成像质感' in SYSTEM_PROMPT
    assert '结合视觉语言和区域布光资料写清主光方向和软硬' in SYSTEM_PROMPT
    assert '不据此给人物设定年龄、长相或气质' in SYSTEM_PROMPT
    assert '补光明显弱于主光' in SYSTEM_PROMPT
    assert '按图判断当前场景的色彩、材质、反差和摄影风格' in SYSTEM_PROMPT


def test_welcome_draft_is_stored_and_its_rewrites_stay_welcome(app_factory):
    with app_factory(concurrency=1) as (client, _app):
        project = create_project(client)
        preview = preview_batch(client, project['id'], style_ids=['chinese_celebration'])
        wait_batch(client, preview['id'])
        slot = client.get(f"/api/projects/{project['id']}").json()['previews'][0]
        album = client.post(f"/api/projects/{project['id']}/moment-drafts", json={'preview_slot_id': slot['id'], 'count': 4})
        assert album.status_code == 201, album.text
        assert album.json()['purpose'] == 'album'
        draft = client.post(f"/api/projects/{project['id']}/moment-drafts", json={
            'preview_slot_id': slot['id'], 'count': 4, 'purpose': 'welcome'})
        assert draft.status_code == 201, draft.text
        assert draft.json()['purpose'] == 'welcome'
        moments = draft.json()['moments']
        assert all(m['shot_size'] in ('full', 'three_quarter') and m['orientation'] == 'portrait' for m in moments)
        swapped = client.post(f"/api/moment-drafts/{draft.json()['id']}/moments/0/rewrite", json={})
        assert swapped.status_code == 200, swapped.text
        assert swapped.json()['purpose'] == 'welcome'
        assert swapped.json()['moments'][0]['shot_size'] in ('full', 'three_quarter')
        bad = client.post(f"/api/projects/{project['id']}/moment-drafts", json={
            'preview_slot_id': slot['id'], 'count': 4, 'purpose': 'poster'})
        assert bad.status_code == 422


def test_director_is_told_the_near_hand_and_that_facing_is_not_gaze():
    """V7.130 (user: 扶正头冠……为什么要用那么别扭的姿势): the groom on the right reached with his far (left) hand across
    his chest while staring at the camera; the director now picks the hand nearer the partner and lets a front face
    look at what the hands are doing."""
    assert '用靠近对方的那只手，手臂不横穿自己的身体' in SYSTEM_PROMPT and '不用左手、右手指定' in SYSTEM_PROMPT
    assert 'facing 只管头转过多少，不管眼睛看哪里' in SYSTEM_PROMPT
    assert '不写一边给对方整理、一边直视镜头' in SYSTEM_PROMPT


def test_front_only_couples_turn_the_body_and_say_where_the_eyes_go():
    """V7.131 (user: 先做方向1和3): customers send one front photo, so clearly visible faces are all front; the director
    turns the body instead (身侧脸正) and never writes 「正脸朝镜头」, which the image model draws as eye contact."""
    assert '身侧脸正' in SYSTEM_PROMPT and '不要每张都是身体正对镜头' in SYSTEM_PROMPT
    assert 'front 的人不写「正脸朝镜头」「脸朝前」这类话' in SYSTEM_PROMPT
    assert '只有正面可用的人，靠身体侧转、低头、偏头和视线的去向让各张有变化' in SYSTEM_PROMPT
    assert '两人一起看镜头的互动不超过一半' in _shot_requirement(4)
    for text in ('新郎扶正头冠，正脸朝镜头、视线略向上。', '新娘靠进他怀里，两人仍正脸朝前。', '新娘他脸对着镜头笑。', '两人脸朝向镜头。'):
        moment = Moment('扶正头冠', 'half', text, 'portrait')
        problems = validate_moment(moment, check_facing_text=True)
        assert any('生图模型会画成直视镜头' in problem for problem in problems), text
        # A user editing a draft by hand is not checked.
        assert validate_moment(moment) == []
    for text in ('新娘身体侧向画面左侧，回头看向镜头笑。', '两人脸贴脸看镜头。', '新郎垂眼看着头纱边。'):
        assert validate_moment(Moment('转身回眸', 'half', text, 'portrait'), check_facing_text=True) == [], text
    turned = Moment('相视浅笑', 'half', '两人面对面站，新娘的脸朝画面右侧。', 'portrait', bride_facing='right')
    assert validate_moment(turned, check_facing_text=True) == []


def test_director_play_and_shooting_texts_do_not_teach_the_banned_wording():
    from app.director import _FRONT_FACE_PHRASE
    from app.reference_styles import REFERENCE_STYLES
    from app.rooms import STYLE_ROOMS
    plays = [area.play or '' for rooms in STYLE_ROOMS.values() for room in rooms for area in room.areas]
    shooting = [style.get('shooting', '') for style in REFERENCE_STYLES]
    assert not [text for text in plays + shooting if _FRONT_FACE_PHRASE.search(text)]


def test_lens_gaze_style_lifts_the_both_looking_cap():
    """V7.133 (user: … 都改，B): 韩系清新's references mostly look into the lens, so its sets drop the V7.131 cap."""
    from app.director import LENS_GAZE
    from app.prompts import STYLE_BY_ID
    plain = _shot_requirement(8)
    lens = _shot_requirement(8, lens_gaze=True)
    assert '两人一起看镜头的互动不超过一半' in plain and LENS_GAZE not in plain
    assert LENS_GAZE in lens and '不超过一半' not in lens
    assert lens == plain.replace('视线跟着动作走，落在对方、手里的东西或画外，也可以一起看向镜头做出动作，但两人一起看镜头的互动不超过一半；', LENS_GAZE)
    assert [sid for sid, style in STYLE_BY_ID.items() if style.get('lens_gaze')] == ['city_story', 'chinese_celebration',
                                                                               'flower_house', 'korean_fresh']


def test_user_actions_reach_the_director_before_the_requirement():
    """V7.134 (user: 我希望AI导演部分，我们可以自己定义动作姿势等部分 … A 和 B 一起做): the user's actions come as a numbered
    block; the first shots follow them, and only the facing and forbidden-word rules still bind them."""
    from app.director import actions_text
    scene = director_scene_text('cinematic_light', single_variant=True)
    actions = ['新郎公主抱新娘', '两人坐在台阶上，新娘靠在新郎肩上']
    plain = _user_prompt('高级光影', scene, 8, _shot_requirement(6, posed=2), [])
    posed = _user_prompt('高级光影', scene, 8, _shot_requirement(6, posed=2), [], actions=actions)
    block = actions_text(actions, 8)
    assert posed == plain.replace('需要的镜头数量：8\n', '需要的镜头数量：8\n' + block)
    assert block.startswith('指定动作（摄影团队和新人亲自定的）：\n1. 新郎公主抱新娘\n2. 两人坐在台阶上，新娘靠在新郎肩上\n第 1～2 个镜头依次按上面的动作写')
    assert '（例如挽手臂只写新娘挽着新郎、不与已拍过的镜头重复）' in block and '十指相扣' not in block and '仍要遵守的只有两条：不写禁用词' in block
    assert '其余 6 个镜头由你按风格设计' in block and '迎宾照' not in block
    assert actions_text([], 8) == '' and _user_prompt('高级光影', scene, 8, '不限。', [], actions=()) == _user_prompt('高级光影', scene, 8, '不限。', [])
    single = actions_text(['新郎单膝跪地递花'], 1)
    assert '这个镜头按上面的动作写' in single and '其余' not in single
    assert '第 1 个镜头按上面的动作写' in actions_text(['新郎单膝跪地递花'], 4)
    assert '第 1～4 个镜头依次' in actions_text(['a', 'b', 'c', 'd'], 4) and '其余' not in actions_text(['a', 'b', 'c', 'd'], 4)


def test_the_composition_covers_only_the_shots_left_to_the_director():
    from app.director import actions_text, is_welcome_requirement, welcome_shot_requirement
    free = _shot_requirement(6, posed=2)
    assert free.startswith('整组和指定动作围绕同一个拍摄主题，以一个主场景为主；其余 6 张按下面的构成安排：标准照 2 张')
    assert free.split('：', 1)[1] == _shot_requirement(6).split('：', 1)[1]
    assert _shot_requirement(0, posed=8) == '全部按指定动作写，景别、机位和画幅按各个动作选，整组的景别有变化。'
    assert _shot_requirement(1, posed=3) == _shot_requirement(1)
    # A welcome set stays a welcome set whatever the user wrote, and the posed shots get the checked rules too.
    assert welcome_shot_requirement(6, posed=2).startswith('其余 6 张都是迎宾照')
    assert welcome_shot_requirement(8) == welcome_shot_requirement(8, posed=0) and welcome_shot_requirement(8).startswith('整组 8 张')
    every = welcome_shot_requirement(0, posed=4)
    assert is_welcome_requirement(every) and is_welcome_requirement(welcome_shot_requirement(6, posed=2))
    assert 'faces_clear 填 true，orientation 填 portrait，shot_size 只用 full 或 three_quarter' in every
    welcome_block = actions_text(['两人朝镜头挥手'], 8, welcome=True)
    assert '这组是迎宾照，指定动作的镜头同样 faces_clear 填 true，orientation 填 portrait，shot_size 只用 full 或 three_quarter。' in welcome_block
    scene = director_scene_text('cinematic_light', single_variant=True)
    assert welcome_block in _user_prompt('高级光影', scene, 8, welcome_shot_requirement(7, posed=1), [], actions=['两人朝镜头挥手'])


def test_mock_director_writes_the_users_actions_first_and_honours_targets():
    director = MockDirector()
    moments = director.write_moments('海边', 'scene', 4, _shot_requirement(2, posed=2), [], scene_count=2,
                                     actions=['新郎公主抱新娘', '两人坐在台阶上。'])
    assert '新郎公主抱新娘' in moments[0].text and '两人坐在台阶上，' in moments[1].text
    assert all('新郎公主抱新娘' not in moment.text for moment in moments[2:])
    kept = director.write_moments('海边', 'scene', 1, '景别保持半身。', [], scene_count=1, actions=['新郎单膝跪地递花'],
                                  target_shot='half', target_orientation='landscape')
    assert (kept[0].shot_size, kept[0].orientation) == ('half', 'landscape')


def test_the_director_must_keep_the_target_shot_and_orientation():
    moment = Moment('相视浅笑', 'full', '50mm 镜头，平视，全身。两人相视浅笑。', 'portrait', 'front', 'front', 1)
    assert validate_moments([moment], target_shot='full', target_orientation='portrait') == []
    assert validate_moments([moment], target_shot='half', target_orientation='landscape') == [
        '第 1 个瞬间：shot_size 必须为 half', '第 1 个瞬间：orientation 必须为 landscape']


def test_the_real_director_sends_the_actions_and_rewrites_a_wrong_shot_size(tmp_path):
    import json

    import httpx
    from app.config import Config
    from app.director import Api88Director, kept_shot_requirement
    sent = []

    def handler(request):
        payload = json.loads(request.content)
        assert payload['model'] == 'gpt-6.2-sol-max'
        assert payload['reasoning_effort'] == 'medium'
        sent.append(payload['messages'][1]['content'])
        shot = 'full' if len(sent) == 1 else 'half'
        moment = {'title': '单膝递花', 'scene': 1, 'faces_clear': True, 'shot_size': shot, 'orientation': 'portrait',
                  'bride_facing': 'front', 'groom_facing': 'front',
                  'text': '整体影调：韩系清新室内肖像，暖白墙衬淡粉花束，反差柔和、画面清透。85mm 镜头，平视。新郎单膝跪地把花递给新娘，两人笑着对视。'}
        return httpx.Response(200, json={'choices': [{'message': {'content': json.dumps({'moments': [moment]}, ensure_ascii=False)}}]})
    config = Config(tmp_path / 'data', 1, '88api', 0, api_key='image', director_api_key='director')
    director = Api88Director(config, model='gpt-6.2-sol-max', transport=httpx.MockTransport(handler))
    moments = director.write_moments('韩系清新', 'scene', 1, kept_shot_requirement('half', 'portrait'), [], scene_count=1,
                                     actions=['新郎单膝跪地递花'], target_shot='half', target_orientation='portrait')
    assert moments[0].shot_size == 'half' and len(sent) == 2
    assert '1. 新郎单膝跪地递花\n这个镜头按上面的动作写' in sent[0]
    assert '景别要求：景别保持半身（shot_size 填 half），画幅保持竖版（orientation 填 portrait）。' in sent[0]
    assert 'shot_size 必须为 half' in sent[1]


def test_face_matching_uses_labeled_images_and_accepts_an_unmatched_role(tmp_path):
    import json

    import httpx
    from PIL import Image
    from app.config import Config
    from app.director import Api88Director

    portrait = tmp_path / 'portrait.png'
    Image.new('RGB', (64, 80)).save(portrait)

    def handler(request):
        payload = json.loads(request.content)
        assert 'reasoning_effort' not in payload
        parts = payload['messages'][1]['content']
        assert [part['text'] for part in parts[:-1] if part['type'] == 'text'] == [
            '造型照 bride', '造型照 groom', '候选人脸 1', '候选人脸 2',
        ]
        schema = payload['response_format']['json_schema']['schema']
        assert schema['required'] == ['bride', 'groom']
        return httpx.Response(200, json={'choices': [{'message': {'content': '{"bride": 2, "groom": null}'}}]})

    config = Config(tmp_path / 'data', 1, '88api', 0, api_key='image', director_api_key='test')
    director = Api88Director(config, model='gemini-4-carbon', transport=httpx.MockTransport(handler))
    assert director.match_faces({'bride': portrait, 'groom': portrait}, [portrait, portrait]) == {'bride': 1}


def test_style_art_planner_uses_scene_and_outfit_images_and_validates_points(tmp_path):
    import json

    import httpx
    import pytest
    from PIL import Image
    from app.config import Config
    from app.director import Api88Director, DirectorFailed

    scene, outfit = tmp_path / 'scene.png', tmp_path / 'outfit.png'
    Image.new('RGB', (90, 60)).save(scene)
    Image.new('RGB', (80, 60)).save(outfit)
    responses = iter((
        {'bride': {'x': 350, 'y': 840}, 'groom': {'x': 650, 'y': 840}},
        {'bride': {'x': 350, 'y': 1200}, 'groom': {'x': 650, 'y': 840}},
    ))

    def handler(request):
        payload = json.loads(request.content)
        parts = payload['messages'][1]['content']
        assert [part['type'] for part in parts] == ['text', 'image_url', 'text', 'image_url', 'text']
        assert '空场景图' in parts[0]['text'] and '两套服饰' in parts[2]['text']
        assert '落脚在两组落地花艺之间' in parts[-1]['text']
        return httpx.Response(200, json={'choices': [{'message': {'content': json.dumps(next(responses))}}]})

    config = Config(tmp_path / 'data', 1, '88api', 0, api_key='image', director_api_key='test')
    director = Api88Director(config, model='test', transport=httpx.MockTransport(handler))
    staging = '落脚在两组落地花艺之间。'
    assert director.plan_style_art(scene, outfit, staging) == ((350, 840), (650, 840))
    with pytest.raises(DirectorFailed, match='没有返回有效的服饰落点'):
        director.plan_style_art(scene, outfit, staging)


def test_the_real_director_retries_when_the_landscape_count_is_wrong(tmp_path):
    import json

    import httpx
    from app.config import Config
    from app.director import Api88Director

    sent = []

    def handler(request):
        sent.append(json.loads(request.content)['messages'][1]['content'])
        moment = {'title': '相视浅笑', 'scene': 1, 'faces_clear': True, 'shot_size': 'half',
                  'orientation': 'landscape' if len(sent) == 1 else 'portrait',
                  'bride_facing': 'front', 'groom_facing': 'front',
                  'text': '整体影调：韩系清新室内肖像，暖白墙衬淡粉花束，反差柔和、画面清透。两人一起看向镜头。'}
        return httpx.Response(200, json={'choices': [{'message': {'content': json.dumps({'moments': [moment]})}}]})

    config = Config(tmp_path / 'data', 1, '88api', 0, api_key='image', director_api_key='director')
    director = Api88Director(config, model='m', transport=httpx.MockTransport(handler))
    moments = director.write_moments('韩系清新', 'scene', 1, _shot_requirement(1), [], scene_count=1, landscape_count=0)
    assert len(sent) == 2 and moments[0].orientation == 'portrait'
    assert '画幅要求：整组必须有 0 张横版（orientation 填 landscape），其余 1 张为竖版' in sent[0]
    assert '横版必须为 0 张，实际为 1 张' in sent[1]


def test_director_retries_missing_overall_style_and_passes_it_to_composition(tmp_path):
    import json

    import httpx
    from app.config import Config
    from app.director import Api88Director
    from app.prompts import compose_moment_prompt, shot_text_from_prompt

    shot = '65mm，胸口高度。右窗斜光照到肩头，炉膛留在暗处。两人站在壁炉旁看向镜头。'
    styled_shot = '整体影调：复古法式室内肖像，暖调饱满，灰绿墙衬象牙白婚纱，轮廓清楚，带细颗粒。' + shot
    sent = []

    def handler(request):
        sent.append(json.loads(request.content)['messages'][1]['content'])
        moment = {'title': '炉前相依', 'scene': 1, 'faces_clear': True, 'shot_size': 'half', 'orientation': 'portrait',
                  'bride_facing': 'front', 'groom_facing': 'front', 'text': styled_shot if len(sent) % 2 == 0 else shot}
        return httpx.Response(200, json={'choices': [{'message': {'content': json.dumps({'moments': [moment]})}}]})

    config = Config(tmp_path / 'data', 1, '88api', 0, api_key='image', director_api_key='director')
    director = Api88Director(config, model='m', transport=httpx.MockTransport(handler))
    scene = director_scene_text('french_couture', room='fireplace', single_variant=True)
    generated, = director.write_moments('法式复古', scene, 1, _shot_requirement(1), [], scene_count=1)
    rewritten = director.rewrite_shot('法式复古', scene, shot, 'half', 'portrait')
    assert len(sent) == 4
    assert all('text 请先写「整体影调：」' in sent[index] for index in (1, 3))
    for moment in (generated, rewritten):
        prompt = compose_moment_prompt('french_couture', moment.text, '3:4', scene=1, room='fireplace', styled=True)
        assert shot_text_from_prompt(prompt) == styled_shot


def test_director_waits_longer_for_model_output_and_reports_read_timeout(tmp_path, caplog):
    import json

    import httpx
    import pytest

    from app.config import Config
    from app.director import Api88Director, DirectorFailed

    key = 'private-director-key'
    requests = []

    def handler(request):
        requests.append(request)
        raise httpx.ReadTimeout(f'read timed out: {key}', request=request)

    config = Config(tmp_path / 'data', 1, '88api', 0, api_key='image', director_pptoken_api_key=key)
    director = Api88Director(config, model='gpt-6.1-sol', provider='pptoken', transport=httpx.MockTransport(handler))

    with pytest.raises(DirectorFailed) as failure:
        director.write_moments('韩系清新', 'scene', 4, _shot_requirement(4), [], scene_count=1)

    assert failure.value.reason == 'AI 导演等待模型响应超时，请稍后再试'
    assert len(requests) == 1
    assert json.loads(requests[0].content)['reasoning_effort'] == 'medium'
    assert requests[0].extensions['timeout'] == {'connect': 60, 'read': 600, 'write': 60, 'pool': 60}
    assert '[REDACTED]' in caplog.text and key not in caplog.text


def _draft_project(client, style_id='seaside_sunset'):
    project = create_project(client)
    preview = preview_batch(client, project['id'], style_ids=[style_id])
    wait_batch(client, preview['id'])
    return project, client.get(f"/api/projects/{project['id']}").json()['previews'][0]


def test_a_draft_follows_the_users_actions_and_checks_them(app_factory):
    with app_factory(concurrency=1) as (client, _app):
        project, slot = _draft_project(client)
        url = f"/api/projects/{project['id']}/moment-drafts"
        draft = client.post(url, json={'preview_slot_id': slot['id'], 'count': 4,
                                       'actions': ['  新郎公主抱新娘 ', '两人坐在台阶上，\n新娘靠在新郎肩上']})
        assert draft.status_code == 201, draft.text
        moments = draft.json()['moments']
        assert [m['requested_action'] for m in moments] == ['新郎公主抱新娘', '两人坐在台阶上， 新娘靠在新郎肩上', None, None]
        assert '新郎公主抱新娘' in moments[0]['text']
        too_many = client.post(url, json={'preview_slot_id': slot['id'], 'count': 4, 'actions': ['a动作'] * 5})
        assert too_many.status_code == 422 and too_many.json()['detail']['code'] == 'too_many_actions'
        too_long = client.post(url, json={'preview_slot_id': slot['id'], 'count': 4, 'actions': ['抱' * 81]})
        assert too_long.status_code == 422 and '第 1 个动作超过 80 个字' in too_long.json()['detail']['message']
        empty = client.post(url, json={'preview_slot_id': slot['id'], 'count': 4, 'actions': ['新郎公主抱新娘', ' ']})
        assert empty.status_code == 422 and empty.json()['detail']['code'] == 'invalid_action'
        # A set the user wrote all of is still a welcome set when asked for one.
        welcome = client.post(url, json={'preview_slot_id': slot['id'], 'count': 4, 'purpose': 'welcome',
                                         'actions': ['两人朝镜头挥手', '新娘挽着新郎的手臂', '两人比心', '新郎侧身做出请的手势']})
        assert welcome.status_code == 201, welcome.text
        assert all(m['shot_size'] in ('full', 'three_quarter') and m['orientation'] == 'portrait' and m['requested_action']
                   for m in welcome.json()['moments'])


def test_one_shot_is_rewritten_from_the_users_action_at_its_shot_size_and_orientation(app_factory):
    with app_factory(concurrency=1) as (client, _app):
        project, slot = _draft_project(client)
        draft = client.post(f"/api/projects/{project['id']}/moment-drafts", json={'preview_slot_id': slot['id'], 'count': 4}).json()
        before = draft['moments'][1]
        url = f"/api/moment-drafts/{draft['id']}/moments/1/rewrite"
        rewritten = client.post(url, json={'action': '新郎单膝跪地把花递给新娘'})
        assert rewritten.status_code == 200, rewritten.text
        after = rewritten.json()['moments'][1]
        assert after['requested_action'] == '新郎单膝跪地把花递给新娘' and '新郎单膝跪地把花递给新娘' in after['text']
        assert (after['shot_size'], after['orientation']) == (before['shot_size'], before['orientation'])
        assert after['title'] != before['title']
        # Another shot size keeps the user's action; 「换一个」 is the director's own shot again.
        target = next(size for size in SHOT_SIZES if size != after['shot_size'])
        resized = client.post(url, json={'shot_size': target}).json()['moments'][1]
        assert resized['shot_size'] == target and resized['requested_action'] == '新郎单膝跪地把花递给新娘'
        assert client.post(url, json={}).json()['moments'][1]['requested_action'] is None
        both = client.post(url, json={'shot_size': 'half', 'action': '新郎单膝跪地把花递给新娘'})
        assert both.status_code == 422 and both.json()['detail']['code'] == 'invalid_rewrite'
        assert client.post(url, json={'action': '  '}).status_code == 422


def test_the_actions_block_matches_docs_section_7_8():
    from app.director import actions_text
    doc = (Path(__file__).resolve().parents[2] / 'docs' / 'prompts.md').read_text()
    section = doc.split('### 7.8 指定动作（V7.134）', 1)[1]
    blocks = re.findall(r'```text\n(.*?)\n```', section, re.S)
    assert blocks[0] == actions_text(['新郎公主抱新娘', '两人坐在台阶上，新娘靠在新郎肩上'], 8).rstrip('\n')
    assert blocks[1] == _shot_requirement(6, posed=2).split('：标准照', 1)[0].replace('6 张', '{M} 张') + '：'
    assert blocks[2] == _shot_requirement(0, posed=8)


def test_an_unbounded_style_gets_the_director_without_the_shared_limits():
    """V7.164 (user: 我们ai导演生成的会不会太保守了？… 你就到这个风格就不要显示这段通用限制不就行了): 街拍's director has no
    limit on camera angles, props, laughs, foregrounds or one main scene; the rules for faces, hands and clothes stay."""
    from app.director import system_prompt
    from app.prompts import STYLE_BY_ID
    assert system_prompt() == SYSTEM_PROMPT
    loose = system_prompt(True)
    for gone in ('极端机位', '夸张特技', '开怀大笑', '不统一安排露齿笑', '以一个主场景为主'):
        assert gone in SYSTEM_PROMPT and gone not in loose
    for kept in ('不描述任何五官的固有形态', '避免多人；', '挽手臂只能是新娘挽着新郎',
                 '服装由摄影团队决定', '参考服饰已有的色块、材质及其受光效果', '必须以「整体影调：」开头', '只输出 JSON'):
        assert kept in loose
    assert '以一个主场景为主' in _shot_requirement(8) and '高处俯拍' not in _shot_requirement(8)
    loose_shots = _shot_requirement(8, unbounded=True)
    assert '以一个主场景为主' not in loose_shots and '俯拍' not in loose_shots and '前景最多' not in loose_shots
    assert STYLE_BY_ID['city_story'].get('director_unbounded') is True
    assert not any(style.get('director_unbounded') for style_id, style in STYLE_BY_ID.items() if style_id != 'city_story')


def test_front_faces_is_an_option_of_the_set(app_factory):
    """V7.187 (user: 恢复之前的提示词，只是设计的时候加一个选项，强制正脸): the V7.131 gaze rule stays the default; a set
    marked 强制正脸 asks every clearly visible face to look into the lens and may use front facings only, also when the
    director rewrites one of its shots."""
    from app.director import FRONT_FACES_GAZE, FRONT_FACES_SHOT, LENS_GAZE
    cap = '视线跟着动作走，落在对方、手里的东西或画外，也可以一起看向镜头做出动作，但两人一起看镜头的互动不超过一半；'
    plain = _shot_requirement(8)
    assert cap in plain
    assert _shot_requirement(8, front_faces=True) == plain.replace(cap, FRONT_FACES_GAZE)
    assert FRONT_FACES_GAZE in _shot_requirement(8, front_faces=True, lens_gaze=True) and LENS_GAZE not in _shot_requirement(8, front_faces=True, lens_gaze=True)
    assert _shot_requirement(1, front_faces=True).endswith(FRONT_FACES_SHOT) and FRONT_FACES_SHOT not in _shot_requirement(1)
    with app_factory(concurrency=1) as (client, app):
        project = create_project(client)
        wait_batch(client, preview_batch(client, project['id'], style_ids=['seaside_sunset'])['id'])
        slot = client.get(f"/api/projects/{project['id']}").json()['previews'][0]
        previous, seen = app.state.director, []

        class Recording:
            def write_moments(self, style, scene, count, shot_requirement, avoid, **kwargs):
                seen.append((shot_requirement, kwargs.get('facings')))
                return previous.write_moments(style, scene, count, shot_requirement, avoid, **kwargs)

            def __getattr__(self, name):
                return getattr(previous, name)

        app.state.director = Recording()
        plain_draft = client.post(f"/api/projects/{project['id']}/moment-drafts", json={'preview_slot_id': slot['id'], 'count': 4})
        assert plain_draft.json()['front_faces'] is False and FRONT_FACES_GAZE not in seen[-1][0]
        forced = client.post(f"/api/projects/{project['id']}/moment-drafts",
                             json={'preview_slot_id': slot['id'], 'count': 4, 'front_faces': True})
        assert forced.status_code == 201, forced.text
        assert forced.json()['front_faces'] is True
        assert FRONT_FACES_GAZE in seen[-1][0] and seen[-1][1] == {'bride': ('front',), 'groom': ('front',)}
        assert client.post(f"/api/moment-drafts/{forced.json()['id']}/moments/0/rewrite", json={}).status_code == 200
        assert seen[-1][0].endswith(FRONT_FACES_SHOT) and seen[-1][1] == {'bride': ('front',), 'groom': ('front',)}
        assert client.get(f"/api/moment-drafts/{forced.json()['id']}").json()['front_faces'] is True


def test_other_writes_go_on_while_the_director_writes(app_factory):
    """A large set keeps the director busy for minutes; the draft request used to hold a write lock all that time, so
    task dispatch and the user's other clicks failed with 'database is locked' (2026-11-18, 服务处理失败)."""
    with app_factory(concurrency=1) as (client, app):
        project = create_project(client)
        wait_batch(client, preview_batch(client, project['id'], style_ids=['seaside_sunset'])['id'])
        slot = client.get(f"/api/projects/{project['id']}").json()['previews'][0]
        previous, written = app.state.director, []

        class WritesMeanwhile:
            def write_moments(self, *args, **kwargs):
                with app.state.db.connect(write=True) as conn:
                    conn.execute("UPDATE projects SET updated_at=? WHERE id=?", ('2026-11-18T00:00:00+00:00', project['id']))
                written.append(True)
                return previous.write_moments(*args, **kwargs)

            def __getattr__(self, name):
                return getattr(previous, name)

        app.state.director = WritesMeanwhile()
        draft = client.post(f"/api/projects/{project['id']}/moment-drafts", json={'preview_slot_id': slot['id'], 'count': 4})
        assert draft.status_code == 201, draft.text
        rewritten = client.post(f"/api/moment-drafts/{draft.json()['id']}/moments/0/rewrite", json={})
        assert rewritten.status_code == 200, rewritten.text
        assert written == [True, True]


def test_director_never_picks_wide_unless_asked():
    """V7.223: the director's own shots are never wide; a wide shot the user picked (or keeps) stays allowed."""
    wide = Moment('草坡相望', 'wide', '整体影调：清新草坪，柔和天光。35mm 镜头，两人站在草坡上相望。', 'portrait', 'front', 'front', 1)
    problems = validate_moments([wide], count=1, scene_count=1)
    assert any('不拍远景' in problem for problem in problems)
    assert not any('不拍远景' in problem for problem in validate_moments([wide], count=1, scene_count=1, target_shot='wide'))
    assert validate_moment(wide) == []
    scene = '场景：草坪。'
    assert '"shot_size": "full | three_quarter | half | close"' in _user_prompt('森系', scene, 1, '不限。', [])
    assert '"shot_size": "wide | full' in _user_prompt('森系', scene, 1, '不限。', [], target_shot='wide')
