from app.prompts import (STYLE_ART_COMBINE_PROMPT, director_scene_text, style_art_combine_prompt,
                         style_art_product_prompt, compose_moment_prompt)
from app.props import PROPS
from conftest import create_project, preview_batch, wait_batch


STYLE = 'chinese_celebration'


def test_prop_catalog_and_project_selection_validation(client_app):
    client, _app = client_app
    project = create_project(client)

    catalog = client.get(f'/api/styles/{STYLE}/props')
    assert catalog.status_code == 200
    assert [item['id'] for item in catalog.json()] == [prop.id for prop in PROPS]
    assert catalog.json()[0]['image_url'] == '/examples/props/prop_bamboo_xi_fan.webp'
    assert catalog.json()[-1]['suited_outfits'] == [
        'celebration_xiuhe_crane', 'celebration_dragon_phoenix', 'celebration_gold_phoenix']

    saved = client.put(f"/api/projects/{project['id']}/styles/{STYLE}/props",
                       json={'prop_ids': ['prop_xi_cards', 'prop_bamboo_xi_fan']})
    assert saved.status_code == 200, saved.text
    assert saved.json()['prop_ids'] == ['prop_bamboo_xi_fan', 'prop_xi_cards']
    assert saved.json()['art']['in_use_id'] is None
    assert client.get(f"/api/projects/{project['id']}/styles/{STYLE}/props").json()['prop_ids'] == saved.json()['prop_ids']

    too_many = client.put(f"/api/projects/{project['id']}/styles/{STYLE}/props",
                          json={'prop_ids': [prop.id for prop in PROPS[:3]]})
    assert too_many.status_code == 422
    wrong_style = client.put(f"/api/projects/{project['id']}/styles/garden_lawn/props",
                             json={'prop_ids': ['prop_bamboo_xi_fan']})
    assert wrong_style.status_code == 422


def test_prop_prompts_keep_empty_case_unchanged_and_describe_selected_props():
    prop = PROPS[0]
    assert style_art_combine_prompt(STYLE) == style_art_combine_prompt(STYLE, props=())
    assert STYLE_ART_COMBINE_PROMPT in style_art_combine_prompt(STYLE)
    assert director_scene_text(STYLE, single_variant=True) == director_scene_text(STYLE, single_variant=True, props=())
    assert '囍字' not in style_art_product_prompt('celebration_xiuhe_crane')

    art_prompt = style_art_combine_prompt(STYLE, props=(prop.id,))
    assert prop.look.removesuffix('。') + '。把这些道具作为场景陈设' in art_prompt
    assert '道具上的「囍」字保留。' in art_prompt
    scene = director_scene_text(STYLE, single_variant=True, props=(prop.id,))
    assert '这组照片可以用的道具：竹编囍字团扇。道具在场景里摆放的位置以服饰场景图为准；' in scene
    moment = '新娘把竹编囍字团扇举在脸边，笑着看向镜头。'
    prompt = compose_moment_prompt(STYLE, moment, '4:3', styled=True, outfit='celebration_xiuhe_crane',
                                  props=(prop.id,))
    assert prop.look in prompt.split('\n\n')[2]
    assert compose_moment_prompt(STYLE, moment, '4:3', styled=True, outfit='celebration_xiuhe_crane') == \
        compose_moment_prompt(STYLE, moment, '4:3', styled=True, outfit='celebration_xiuhe_crane', props=())


def test_cancelling_props_reuses_the_existing_empty_art_without_a_selection_task(app_factory):
    with app_factory(style_art='on') as (client, app):
        project = create_project(client)
        first = preview_batch(client, project['id'], style_ids=[STYLE])
        wait_batch(client, first['id'])
        with app.state.db.connect() as conn:
            empty_art = dict(conn.execute("SELECT * FROM style_arts WHERE style_id=? AND props=''", (STYLE,)).fetchone())

        selected = client.put(f"/api/projects/{project['id']}/styles/{STYLE}/props",
                              json={'prop_ids': ['prop_bamboo_xi_fan']})
        assert selected.status_code == 200
        prop_preview = preview_batch(client, project['id'], request_id='props-preview', style_ids=[STYLE])
        wait_batch(client, prop_preview['id'])
        with app.state.db.connect() as conn:
            prop_art = dict(conn.execute("SELECT * FROM style_arts WHERE style_id=? AND props='prop_bamboo_xi_fan'",
                                         (STYLE,)).fetchone())
        assert prop_art['id'] != empty_art['id']

        batches_before_cancel = client.get(f"/api/projects/{project['id']}/batches").json()
        cleared = client.put(f"/api/projects/{project['id']}/styles/{STYLE}/props", json={'prop_ids': []})
        assert cleared.status_code == 200
        assert cleared.json()['art']['in_use_id'] == empty_art['id']
        assert client.get(f"/api/projects/{project['id']}/batches").json() == batches_before_cancel

        stylist_calls = len(app.state.stylist.calls)
        reused = preview_batch(client, project['id'], request_id='empty-again', style_ids=[STYLE])
        wait_batch(client, reused['id'])
        assert len(app.state.stylist.calls) == stylist_calls
