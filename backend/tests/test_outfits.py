"""Fixed outfits (V7.17): the text a sample wears is what its set, its director and its later shots wear."""

from pathlib import Path

from conftest import create_director_photo_batch, create_project, preview_batch, wait_batch
from app.prompts import (OUTFIT_BY_ID, OUTFIT_RULE, OUTFITS, RETIRED_OUTFIT_IDS, RETIRED_STYLE_IDS, SHORT_BRIDAL_OUTFIT_IDS,
                         STYLE_BY_ID, STYLE_OUTFITS, compose_moment_prompt,
                         director_scene_text, outfit_text)
from test_styling import batch_tasks, detail, make_looks

DOC = (Path(__file__).resolve().parents[2] / 'docs' / 'prompts.md').read_text()


def test_every_active_style_has_outfits_and_the_doc_has_their_text():
    # Styles retired after they got outfits (V7.23) keep them, so their existing samples refresh in the same outfit.
    assert set(STYLE_OUTFITS) >= set(STYLE_BY_ID) - RETIRED_STYLE_IDS
    for style_id, outfits in STYLE_OUTFITS.items():
        assert set(SHORT_BRIDAL_OUTFIT_IDS) <= set(outfits)
        assert outfits[0] not in SHORT_BRIDAL_OUTFIT_IDS
    offered = {outfit for outfits in STYLE_OUTFITS.values() for outfit in outfits}
    # V7.51: the retired hat outfits are offered by no style but kept for the pictures shot in them.
    assert offered | RETIRED_OUTFIT_IDS == set(OUTFIT_BY_ID) and not offered & RETIRED_OUTFIT_IDS
    assert len(OUTFITS) == len(OUTFIT_BY_ID)
    assert OUTFIT_RULE in DOC
    for outfit in OUTFITS:
        assert outfit.bride in DOC and outfit.groom in DOC and outfit.headwear in DOC


def test_short_hair_friendly_outfits_are_selectable_in_every_style(client_app):
    client, _app = client_app
    project = create_project(client)
    options = client.get('/api/look-options').json()
    for style_id, outfits in STYLE_OUTFITS.items():
        assert set(SHORT_BRIDAL_OUTFIT_IDS) <= set(options['style_outfits'][style_id])
        assert options['style_outfits'][style_id][0] == outfits[0]
    for outfit_id in SHORT_BRIDAL_OUTFIT_IDS:
        outfit = OUTFIT_BY_ID[outfit_id]
        assert outfit.bride in DOC and outfit.groom in DOC and outfit.headwear in DOC
    for style_id in ('chinese_traditional', 'night_ceremony'):
        for outfit_id in SHORT_BRIDAL_OUTFIT_IDS:
            response = client.put(f"/api/projects/{project['id']}/style-outfits/{style_id}",
                                  json={'outfit_id': outfit_id})
            assert response.status_code == 200
            assert response.json()['style_outfits'][style_id] == outfit_id


def test_a_shot_and_the_director_read_the_outfit_not_the_old_costume():
    prompt = compose_moment_prompt('chinese_traditional', '50mm 镜头。', '3:4', scene=1, styled=True, outfit='xiuhe')
    assert outfit_text('xiuhe') in prompt and OUTFIT_RULE in prompt
    assert '长袍马褂' not in prompt and '中式金饰头饰' not in prompt
    scene = director_scene_text('chinese_traditional', single_variant=True, outfit='xiuhe')
    assert outfit_text('xiuhe') in scene and '妆容方向' not in scene
    # Pictures from before outfits keep the old text.
    assert '长袍马褂' in compose_moment_prompt('chinese_traditional', '50mm 镜头。', '3:4', scene=1, styled=True)


def test_a_sample_wears_the_chosen_outfit_and_its_set_keeps_it_after_the_choice_changes(client_app, monkeypatch):
    # V7.73: the sample moved to new_chinese is made without a set, as that style's samples were.
    from app import rooms
    monkeypatch.setitem(rooms.STYLE_ROOMS, 'city_story', ())
    client, app = client_app
    project = create_project(client)
    # new_chinese is the one style with two outfits, retired in V7.23: give the project a sample made before that.
    wait_batch(client, preview_batch(client, project['id'], request_id='before', style_ids=['city_story'])['id'])
    with app.state.db.connect(write=True) as conn:
        # A sample from before outfits records none (V7.115); made again, it takes the chosen outfit.
        conn.execute("UPDATE photo_slots SET style_id='new_chinese',outfit_id=NULL WHERE project_id=? AND kind='preview'", (project['id'],))
        conn.execute("UPDATE generation_tasks SET style_id='new_chinese' WHERE project_id=?", (project['id'],))
    assert detail(client, project['id'])['style_outfits']['new_chinese'] == 'new_chinese_gown'
    url = f"/api/projects/{project['id']}/style-outfits/new_chinese"
    assert client.put(url, json={'outfit_id': 'xiuhe'}).status_code == 422
    assert client.put(url, json={'outfit_id': 'mamian'}).json()['style_outfits']['new_chinese'] == 'mamian'
    batch = preview_batch(client, project['id'], request_id='mamian', style_ids=['new_chinese'])
    wait_batch(client, batch['id'])
    assert OUTFIT_BY_ID['mamian'].bride in batch_tasks(client, batch['id'])[0]['prompt']

    client.put(url, json={'outfit_id': 'new_chinese_gown'})
    sample, = detail(client, project['id'])['previews']
    assert sample['outfit']['id'] == 'mamian'
    photos = create_director_photo_batch(client, project['id'], sample['id'], request_id='set').json()
    wait_batch(client, photos['id'])
    prompts = [task['prompt'] for task in batch_tasks(client, photos['id'])]
    assert prompts and all(OUTFIT_BY_ID['mamian'].bride in prompt for prompt in prompts)

    slot = detail(client, project['id'])['photos'][0]
    boost = client.post(f"/api/slots/{slot['id']}/regenerate", json={'client_request_id': 'boost', 'mode': 'identity_boost'})
    assert boost.status_code == 201, boost.text
    assert OUTFIT_BY_ID['mamian'].bride in batch_tasks(client, boost.json()['id'])[0]['prompt']
    # V7.115: a retired style only makes its cards again, each in its own outfit (a new outfit would be a new card).
    again = preview_batch(client, project['id'], request_id='gown', style_ids=['new_chinese'])
    assert OUTFIT_BY_ID['mamian'].bride in batch_tasks(client, again['id'])[0]['prompt']
    assert len(detail(client, project['id'])['previews']) == 1


def test_a_retired_outfit_cannot_be_picked_and_an_old_choice_falls_back_to_the_first(app_factory):
    """V7.51: the French hat outfits are no longer offered (V7.60: nor the three after them)."""
    from conftest import create_project
    with app_factory() as (client, app):
        project = create_project(client)
        response = client.put(f"/api/projects/{project['id']}/style-outfits/french_couture", json={'outfit_id': 'french_flower_hat'})
        assert response.status_code == 422
        with app.state.db.connect(write=True) as conn:  # a choice made before V7.51
            conn.execute('INSERT INTO project_outfits (project_id,style_id,outfit_id) VALUES (?,?,?)',
                         (project['id'], 'french_couture', 'french_rose_taffeta'))
        assert client.get(f"/api/projects/{project['id']}").json()['style_outfits']['french_couture'] == 'french_lace_offshoulder'


def test_another_outfit_in_the_same_scene_is_a_card_of_its_own(client_app):
    """V7.115 (user: 不同服饰相同场景也可以单独开卡片): a sample is its style, room and outfit. The same outfit makes the
    card again; another outfit opens a new card; a card made again by id keeps its own outfit."""
    client, _app = client_app
    project = create_project(client)
    style, (first, second, *_rest) = 'city_story', STYLE_OUTFITS['city_story']
    url = f"/api/projects/{project['id']}/previews"

    def make(request_id, outfit=None, **body):
        body = {'client_request_id': request_id, **body}
        if outfit is not None:
            body.update(style_ids=[style], rooms={style: ['brick_street']}, outfits={style: outfit})
        response = client.post(url, json=body)
        assert response.status_code == 201, response.text
        wait_batch(client, response.json()['id'])
        return response.json()

    # Makes the looks and the first sample: the first room, in the first outfit.
    preview_batch(client, project['id'], request_id='look', style_ids=[style])
    make('first', first)
    cards = [slot for slot in detail(client, project['id'])['previews'] if (slot['room'] or {}).get('id') == 'brick_street']
    assert [slot['outfit']['id'] for slot in cards] == [first]
    make('first-again', first)
    make('second', second)
    cards = [slot for slot in detail(client, project['id'])['previews'] if (slot['room'] or {}).get('id') == 'brick_street']
    assert sorted(slot['outfit']['id'] for slot in cards) == sorted([first, second])
    old = next(slot for slot in cards if slot['outfit']['id'] == first)
    assert old['version_count'] == 3

    # The choice is now the second outfit; making the first card again still wears the first.
    again = make('refresh', slot_ids=[old['id']])
    assert OUTFIT_BY_ID[first].bride in batch_tasks(client, again['id'])[0]['prompt']
    assert next(slot for slot in detail(client, project['id'])['previews'] if slot['id'] == old['id'])['version_count'] == 4
    assert client.post(url, json={'client_request_id': 'mixed', 'slot_ids': [old['id']], 'style_ids': [style]}).status_code == 422
    assert client.post(url, json={'client_request_id': 'missing', 'slot_ids': ['nope']}).status_code == 404


def test_a_shot_says_how_the_veil_is_worn_or_that_there_is_none():
    """V7.117 (user: 头纱老是不整齐，比如不对称；缎面折边工字褶蓬裙明明没有头纱): with the style art the outfit's words
    are not sent, so the shot says it: a veil falls neat and even, an outfit without one has none, a hat neither."""
    from app.prompts import NO_VEIL, VEIL_NEAT, compose_moment_prompt, veil_sentence
    assert veil_sentence('bridal_satin_pleat') == NO_VEIL
    assert veil_sentence('bridal_petal_tulle') == VEIL_NEAT
    assert veil_sentence('french_hat_ballgown') == '' and veil_sentence('french_flower_hat') == ''
    assert veil_sentence(None) == ''
    for outfit, sentence in (('bridal_satin_pleat', NO_VEIL), ('bridal_petal_tulle', VEIL_NEAT)):
        for art in (True, False):
            prompt = compose_moment_prompt('minimal_bridal', '两人并肩站着看镜头。', '3:4', scene=1, styled=True,
                                           outfit=outfit, art=art, room='light_gray')
            assert sentence in prompt
        assert '和头纱清楚' not in prompt


def test_arm_in_arm_is_the_bride_taking_his_arm():
    """V7.117 (user: 不要丈夫挽着新娘的手，只能新娘挽着丈夫的手): the director is told so, and a shot where she takes his
    arm says how the arms go; the note is not part of the director's text."""
    from app.director import SYSTEM_PROMPT
    from app.prompts import ARM_NOTE, compose_moment_prompt, shot_text_from_prompt
    assert '挽手臂只能是新娘挽着新郎' in SYSTEM_PROMPT and '姿势合乎常理' in SYSTEM_PROMPT
    text = '新娘挽着新郎的手臂，两人看镜头笑。'
    prompt = compose_moment_prompt('minimal_bridal', text, '3:4', scene=1, styled=True, outfit='bridal_satin_pleat',
                                   art=True, room='light_gray')
    assert ARM_NOTE in prompt and shot_text_from_prompt(prompt) == text
    plain = compose_moment_prompt('minimal_bridal', '两人额头相抵。', '3:4', scene=1, styled=True,
                                  outfit='bridal_satin_pleat', art=True, room='light_gray')
    assert ARM_NOTE not in plain


def test_a_shot_with_the_style_art_names_the_outfit_headpiece():
    """V7.129 (user: 服饰图如果有头饰，我们必须在生成成片的时候提示词强调一下有这个头饰): with the style art the outfit's
    words are not sent, so every live outfit with a headpiece other than a veil or a hat names it in the shot."""
    import re
    from app.prompts import (OUTFIT_BY_ID, OUTFIT_HEADPIECES, STYLE_OUTFITS, compose_moment_prompt, has_hat,
                             headpiece_sentence)
    live = {outfit for outfits in STYLE_OUTFITS.values() for outfit in outfits}
    named = re.compile(r'(?<![不加另])(?<!不戴)(?:发冠|花冠|花环|发簪|玉簪|发饰|发夹|发梳|发箍|头花|蝴蝶|小花(?!束)|白花|绢花|缎带)')
    veil_only = {'korean_fresh_satin_peplum'}  # V7.287: its butterflies are on the veil, not a headpiece
    wearing = {outfit for outfit in live - veil_only
               if not has_hat(outfit) and named.search(OUTFIT_BY_ID[outfit].headwear.split('捧花')[0])}
    assert set(OUTFIT_HEADPIECES) == wearing
    assert headpiece_sentence('bridal_petal_tulle', '第三张') == '' and headpiece_sentence(None, '第三张') == ''
    assert headpiece_sentence('french_hat_ballgown', '第三张') == ''
    sentence = headpiece_sentence('bridal_satin_pleat', '第三张')
    assert sentence.startswith('头饰：新娘戴着第三张图中的头饰——小巧的珍珠发夹，别在发髻一侧；')
    with_art = compose_moment_prompt('minimal_bridal', '两人并肩站着看镜头。', '3:4', scene=1, styled=True,
                                     outfit='bridal_satin_pleat', art=True, room='light_gray')
    assert sentence in with_art
    # Without the art the outfit's own words already say the headpiece.
    without_art = compose_moment_prompt('minimal_bridal', '两人并肩站着看镜头。', '3:4', scene=1, styled=True,
                                        outfit='bridal_satin_pleat', art=False, room='light_gray')
    assert '头饰：新娘戴着' not in without_art and '珍珠发夹' in without_art


def test_no_outfit_wears_a_crystal_crown():
    """V7.287 (user: 所有带这种头冠的都改成无头冠的，因为头冠很容易有问题，还不如去掉): the six crowned outfits say she
    wears none, and a shot with the style art does not ask for one."""
    from app.prompts import OUTFIT_BY_ID, OUTFIT_HEADPIECES, compose_moment_prompt
    crowned = ('champagne_couture', 'french_halter_mermaid', 'bridal_puff_train', 'korean_fresh_petal_square',
               'korean_fresh_satin_peplum', 'night_sparkle_train')
    for outfit in crowned:
        assert outfit not in OUTFIT_HEADPIECES and '不戴发冠' in OUTFIT_BY_ID[outfit].headwear
    assert not any('水晶发冠' in piece for piece in OUTFIT_HEADPIECES.values())
    shot = compose_moment_prompt('minimal_bridal', '两人并肩站着看镜头。', '3:4', scene=1, styled=True,
                                 outfit='bridal_puff_train', art=True, room='light_gray')
    assert '头饰：新娘戴着' not in shot and '水晶发冠' not in shot


def test_french_hatless_outfits_wear_their_own_veil_sentence():
    """V7.157 (user: 没有头纱，或者轻薄头纱…而不是那种有头箍，帽子得): a veil over the head is not the veil fixed behind the
    hair, and none of the three outfits counts as a hat."""
    from app.prompts import NO_VEIL, VEIL_NEAT, VEIL_OVER_HEAD, STYLE_OUTFITS, has_hat, veil_sentence
    new = ('french_mantilla_lace', 'french_satin_shortveil', 'french_offshoulder_flowers')
    assert set(new) <= set(STYLE_OUTFITS['french_couture']) and not any(has_hat(outfit) for outfit in new)
    assert veil_sentence('french_mantilla_lace') == VEIL_OVER_HEAD
    assert veil_sentence('french_satin_shortveil') == VEIL_NEAT
    assert veil_sentence('french_offshoulder_flowers') == NO_VEIL
