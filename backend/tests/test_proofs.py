"""Proof sheets (选片包): stable numbers, export options, and incremental updates."""

from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

from app.color_grade import grade_image
from app.proofs import _draw_watermark, local_folder
from conftest import ScriptedGenerator, create_project
from test_album_operations import ready_photos, ready_preview


def big_picture(path: Path):
    Image.new('RGB', (2400, 3200), (200, 180, 170)).save(path, 'PNG')


def test_windows_folder_is_read_through_wsl_mount():
    assert local_folder(r'D:\百度网盘\选片') == Path('/mnt/d/百度网盘/选片')
    assert local_folder('"C:/Users/me/Pan"') == Path('/mnt/c/Users/me/Pan')
    assert local_folder('/home/me/pan') == Path('/home/me/pan')
    assert local_folder(r'\\wsl.localhost\Ubuntu-26.04\home\me\VowFrame\output\CBaiduSyncdisk') == \
        Path('/home/me/VowFrame/output/CBaiduSyncdisk')
    assert local_folder('\\\\wsl$\\Ubuntu\\home\\me\\') == Path('/home/me')


def test_watermark_uses_three_background_areas_and_skips_full_foreground():
    source = Image.new('RGB', (600, 900), (200, 180, 170))
    foreground = Image.new('L', source.size)
    ImageDraw.Draw(foreground).rectangle((0, 0, 300, 899), fill=255)
    proof = source.copy()
    _draw_watermark(proof, '喜帧摄影 · 样片', foreground)
    difference = ImageChops.difference(source, proof)
    assert difference.crop((0, 0, 301, 900)).getbbox() is None
    assert all(difference.crop((301, top, 600, top + 300)).getbbox() for top in (0, 300, 600))

    proof = source.copy()
    _draw_watermark(proof, '喜帧摄影 · 样片', Image.new('L', source.size, 255))
    assert ImageChops.difference(source, proof).getbbox() is None


def test_proof_export_numbers_stay_with_samples_and_photos(app_factory, tmp_path):
    with app_factory(generator=ScriptedGenerator(), concurrency=1) as (client, app):
        project = create_project(client)
        project = client.patch(f"/api/projects/{project['id']}", json={'name': '张三李四'}).json()
        url = f"/api/projects/{project['id']}/proofs"

        missing = client.post(url, json={'slot_ids': ['x']})
        assert missing.status_code == 409 and missing.json()['detail']['code'] == 'proof_dir_missing'
        bad = client.patch('/api/settings', json={'proof_dir': str(tmp_path / 'nowhere')})
        assert bad.status_code == 422 and bad.json()['detail']['code'] == 'invalid_proof_dir'
        assert client.patch('/api/settings', json={'proof_dir': str(tmp_path)}).json()['proof_dir'] == str(tmp_path)

        preview, photos = ready_photos(client, project['id'], count=4)
        with app.state.db.connect() as conn:
            first_file = conn.execute(
                'SELECT asset.file_path FROM photo_slots s JOIN photo_versions v ON v.id=s.current_version_id '
                'JOIN image_assets asset ON asset.id=v.image_asset_id WHERE s.id=?', (photos[0]['id'],)).fetchone()[0]
        big_picture(app.state.config.data_dir / first_file)
        everything = [preview['id'], *(slot['id'] for slot in photos)]

        # 2026-11-17 (user: 我导出肯定希望可以选择啊？): nothing picked is refused, and a slot of another project too.
        assert client.post(url, json={'slot_ids': []}).json()['detail']['code'] == 'no_photos'
        assert client.post(url, json={'slot_ids': ['nope']}).json()['detail']['code'] == 'invalid_slots'

        result = client.post(url, json={'slot_ids': everything})
        assert result.status_code == 200, result.text
        assert result.json() == {'folder': f'{tmp_path}/张三李四', 'count': 5, 'written': 5, 'removed': []}
        project_folder = tmp_path / '张三李四'
        folder = project_folder / '街拍故事'
        assert sorted(path.name for path in folder.iterdir()) == ['01.jpg', '02.jpg', '03.jpg', '04.jpg', '05.jpg']
        with Image.open(folder / '02.jpg') as proof:
            assert proof.format == 'JPEG' and max(proof.size) == 1600
        detail = client.get(f"/api/projects/{project['id']}").json()
        # The sample was made first, so it is 01; the photos follow.
        assert next(slot for slot in detail['previews'] if slot['id'] == preview['id'])['proof_number'] == 1
        numbers = {slot['id']: slot['proof_number'] for slot in detail['photos']}
        assert [numbers[slot['id']] for slot in photos] == [2, 3, 4, 5]
        assert all(slot['proof_shown'] for slot in detail['photos'])

        # Unchanged pictures are not written again, so the Netdisk client does not upload them again.
        assert client.post(url, json={'slot_ids': everything}).json()['written'] == 0

        flawed = photos[1]['id']
        unselected = (folder / '03.jpg').read_bytes()
        partial = client.post(url, json={'slot_ids': [photos[0]['id']], 'number': False}).json()
        assert partial == {'folder': str(project_folder), 'count': 1, 'written': 1, 'removed': []}
        assert (folder / '03.jpg').read_bytes() == unselected
        detail = client.get(f"/api/projects/{project['id']}").json()
        assert all(slot['proof_shown'] for slot in [*detail['previews'], *detail['photos']]
                   if slot['id'] in everything)

        # New photos get numbers only when picked; a deleted photo's number is never given again.
        assert client.delete(f"/api/slots/{flawed}").status_code == 204
        _, more = ready_photos(client, project['id'], request_id='more', count=4)
        after = [slot for slot in more if slot['id'] not in everything]
        assert len(after) == 4
        selection = [after[2]['id'], after[0]['id']]
        again = client.post(url, json={'slot_ids': selection}).json()
        assert again == {'folder': str(project_folder), 'count': 2, 'written': 2, 'removed': []}
        assert sorted(path.name for path in folder.iterdir()) == [f'{number:02d}.jpg' for number in range(1, 8)]
        assert (folder / '03.jpg').read_bytes() == unselected
        final = {slot['id']: slot['proof_number'] for slot in client.get(f"/api/projects/{project['id']}").json()['photos']}
        assert final[after[0]['id']] == 6 and final[after[2]['id']] == 7
        assert final[after[1]['id']] is None and final[after[3]['id']] is None

        other_preview = ready_preview(client, project['id'], 'chinese_celebration')
        (folder / '01.jpg').rename(project_folder / '01.jpg')
        manual_folder = project_folder / '手动整理'
        manual_folder.mkdir()
        (manual_folder / '01.jpg').touch()
        (folder / '备注.txt').touch()
        city_files = {path.name: path.read_bytes() for path in folder.iterdir()}
        grouped = client.post(url, json={'slot_ids': [other_preview['id']]}).json()
        assert grouped == {'folder': str(project_folder), 'count': 1, 'written': 1, 'removed': []}
        assert {path.name: path.read_bytes() for path in folder.iterdir()} == city_files
        assert (project_folder / '01.jpg').is_file()
        other_proof = project_folder / '喜嫁新中式' / '08.jpg'
        other_content = other_proof.read_bytes()
        regrouped = client.post(url, json={'slot_ids': selection}).json()
        assert regrouped == {'folder': str(project_folder), 'count': 2, 'written': 0, 'removed': []}
        assert other_proof.read_bytes() == other_content
        detail = client.get(f"/api/projects/{project['id']}").json()
        shown = {slot['id'] for slot in [*detail['previews'], *detail['photos']] if slot['proof_shown']}
        assert shown == (set(everything) - {flawed}) | set(selection) | {other_preview['id']}
        assert (manual_folder / '01.jpg').is_file() and (folder / '备注.txt').is_file()

        # Clearing the setting turns the export off again.
        assert client.patch('/api/settings', json={'proof_dir': ''}).json()['proof_dir'] is None


def test_proof_export_groups_different_styles_in_collection_folder(app_factory, tmp_path):
    with app_factory(generator=ScriptedGenerator(), concurrency=1) as (client, _):
        project_id = create_project(client)['id']
        project_url = f'/api/projects/{project_id}'
        assert client.patch(project_url, json={'name': '婚纱照'}).status_code == 200
        assert client.patch('/api/settings', json={'proof_dir': str(tmp_path)}).status_code == 200
        first = ready_preview(client, project_id, 'city_story')['id']
        second = ready_preview(client, project_id, 'chinese_celebration')['id']

        proofs_url = f'{project_url}/proofs'
        assert client.post(proofs_url, json={'slot_ids': [first]}).status_code == 200
        project_folder = tmp_path / '婚纱照'
        style_file = project_folder / '街拍故事' / '01.jpg'
        previous_content = style_file.read_bytes()

        collection_url = f'{project_url}/photo-collections'
        created = client.post(collection_url, json={'name': '客片初选', 'slot_ids': [first]})
        assert created.status_code == 201, created.text
        collection_id = created.json()['id']
        selection = {'collection_id': collection_id, 'slot_ids': [first, second]}
        refused = client.post(proofs_url, json=selection)
        assert refused.status_code == 422 and refused.json()['detail']['code'] == 'invalid_slots'
        assert not (project_folder / '客片初选').exists()

        assert client.patch(f'{collection_url}/{collection_id}/members',
                            json={'action': 'add', 'slot_ids': [second]}).status_code == 204
        assert client.patch(f'{collection_url}/{collection_id}', json={'name': '客片精选'}).status_code == 204
        result = client.post(proofs_url, json=selection)
        assert result.status_code == 200, result.text
        folder = project_folder / '客片精选'
        assert result.json() == {'folder': str(folder), 'count': 2, 'written': 2, 'removed': []}
        assert sorted(path.name for path in folder.iterdir()) == ['01.jpg', '02.jpg']
        assert sorted(path.name for path in project_folder.iterdir()) == ['客片精选', '街拍故事']
        assert style_file.read_bytes() == previous_content
        assert client.post(proofs_url, json=selection).json()['written'] == 0


def test_proof_export_options_original_watermark_and_number(app_factory, tmp_path):
    """2026-11-17 (user: 我希望导出可以选择原图导出，也可以选择带不带水印，编号)."""
    with app_factory(generator=ScriptedGenerator(), concurrency=1) as (client, app):
        project = create_project(client)
        project = client.patch(f"/api/projects/{project['id']}", json={'name': '选项'}).json()
        url = f"/api/projects/{project['id']}/proofs"
        client.patch('/api/settings', json={'proof_dir': str(tmp_path)})
        _, photos = ready_photos(client, project['id'], count=4)
        slot = photos[0]['id']
        with app.state.db.connect() as conn:
            stored = app.state.config.data_dir / conn.execute(
                'SELECT asset.file_path FROM photo_slots s JOIN photo_versions v ON v.id=s.current_version_id '
                'JOIN image_assets asset ON asset.id=v.image_asset_id WHERE s.id=?', (slot,)).fetchone()[0]
        big_picture(stored)
        folder = tmp_path / '选项' / '街拍故事'

        # A watermark needs its text in the settings first.
        refused = client.post(url, json={'slot_ids': [slot], 'watermark': True})
        assert refused.status_code == 409 and refused.json()['detail']['code'] == 'proof_watermark_missing'
        assert client.patch('/api/settings', json={'proof_watermark': '  喜帧摄影 · 样片 '}).json()['proof_watermark'] == '喜帧摄影 · 样片'
        assert client.patch('/api/settings', json={'proof_watermark': 'x' * 31}).status_code == 422

        # Full size, nothing drawn: the stored file itself, under the proof number.
        result = client.post(url, json={'slot_ids': [slot], 'original': True, 'number': False}).json()
        assert result['count'] == 1 and sorted(p.name for p in folder.iterdir()) == ['01.png']
        assert (folder / '01.png').read_bytes() == stored.read_bytes()

        # Full size with the watermark: a JPEG of the same size, and the PNG of the last export leaves the folder.
        result = client.post(url, json={'slot_ids': [slot], 'original': True, 'number': False, 'watermark': True}).json()
        assert result['removed'] == ['街拍故事/01.png'] and sorted(p.name for p in folder.iterdir()) == ['01.jpg']
        with Image.open(folder / '01.jpg') as picture:
            assert picture.format == 'JPEG' and picture.size == (2400, 3200)
            watermarked = picture.convert('RGB')
        plain = Image.open(stored).convert('RGB')
        assert watermarked.crop((0, 240, 2400, 900)).getextrema() != plain.crop((0, 240, 2400, 900)).getextrema()
        corner = watermarked.crop((0, 3000, 400, 3200)).getextrema()
        assert all(high - low < 12 for low, high in corner)

        # The default stays as before: 1600 px with the number.
        client.post(url, json={'slot_ids': [slot]})
        with Image.open(folder / '01.jpg') as picture:
            assert max(picture.size) == 1600

        original = Image.new('RGB', (180, 220), (219, 184, 164))
        original.save(stored, 'PNG')
        source_bytes = stored.read_bytes()
        grade_data = {'slot_ids': [slot], 'original': True, 'number': False, 'grade': 'city_reference'}
        graded = client.post(url, json=grade_data)
        assert graded.status_code == 200 and graded.json()['removed'] == ['街拍故事/01.jpg']
        with Image.open(folder / '01.png') as picture:
            assert picture.size == original.size
            assert picture.tobytes() == grade_image(original, 'city_reference').tobytes() != original.tobytes()
        assert client.post(url, json=grade_data).json()['written'] == 0

        numbered = client.post(url, json={**grade_data, 'original': False, 'number': True})
        assert numbered.status_code == 200 and numbered.json()['removed'] == ['街拍故事/01.png']
        with Image.open(folder / '01.jpg') as picture:
            expected = grade_image(original, 'city_reference').getpixel((90, 80))
            assert max(abs(got - want) for got, want in zip(picture.getpixel((90, 80)), expected)) <= 3
            assert picture.crop((0, 160, 65, 220)).getextrema() != grade_image(original, 'city_reference').getextrema()
        assert stored.read_bytes() == source_bytes
