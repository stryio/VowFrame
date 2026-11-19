"""Proof sheets (选片包): stable numbers, small numbered JPEGs in the proof folder, stale pictures taken out."""

import io
from pathlib import Path

from PIL import Image

from app.proofs import local_folder
from conftest import ScriptedGenerator, create_project
from test_album_operations import ready_photos


def big_picture(path: Path):
    Image.new('RGB', (2400, 3200), (200, 180, 170)).save(path, 'PNG')


def test_windows_folder_is_read_through_wsl_mount():
    assert local_folder(r'D:\百度网盘\选片') == Path('/mnt/d/百度网盘/选片')
    assert local_folder('"C:/Users/me/Pan"') == Path('/mnt/c/Users/me/Pan')
    assert local_folder('/home/me/pan') == Path('/home/me/pan')
    assert local_folder(r'\\wsl.localhost\Ubuntu-26.04\home\me\VowFrame\output\CBaiduSyncdisk') == \
        Path('/home/me/VowFrame/output/CBaiduSyncdisk')
    assert local_folder('\\\\wsl$\\Ubuntu\\home\\me\\') == Path('/home/me')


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
        folder = tmp_path / '张三李四'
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

        # A flawed photo left unticked leaves the folder and keeps its number; ticked again, it comes back as 03.
        flawed = photos[1]['id']
        kept = [slot_id for slot_id in everything if slot_id != flawed]
        assert client.post(url, json={'slot_ids': kept}).json()['removed'] == ['03.jpg']
        detail = client.get(f"/api/projects/{project['id']}").json()
        shown = {slot['id']: slot['proof_shown'] for slot in detail['photos']}
        assert shown[flawed] is False and shown[photos[0]['id']] is True
        assert client.post(url, json={'slot_ids': everything}).json()['written'] == 1
        assert (folder / '03.jpg').is_file()

        # New photos get numbers only when picked; a deleted photo's number is never given again.
        assert client.delete(f"/api/slots/{flawed}").status_code == 204
        _, more = ready_photos(client, project['id'], request_id='more', count=4)
        after = [slot for slot in more if slot['id'] not in everything]
        assert len(after) == 4
        again = client.post(url, json={'slot_ids': [*kept, after[2]['id'], after[0]['id']]}).json()
        assert again['removed'] == ['03.jpg'] and again['count'] == 6
        assert sorted(path.name for path in folder.iterdir()) == ['01.jpg', '02.jpg', '04.jpg', '05.jpg', '06.jpg', '07.jpg']
        final = {slot['id']: slot['proof_number'] for slot in client.get(f"/api/projects/{project['id']}").json()['photos']}
        assert final[after[0]['id']] == 6 and final[after[2]['id']] == 7
        assert final[after[1]['id']] is None and final[after[3]['id']] is None

        # Clearing the setting turns the export off again.
        assert client.patch('/api/settings', json={'proof_dir': ''}).json()['proof_dir'] is None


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
        folder = tmp_path / '选项'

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
        assert result['removed'] == ['01.png'] and sorted(p.name for p in folder.iterdir()) == ['01.jpg']
        with Image.open(folder / '01.jpg') as picture:
            assert picture.format == 'JPEG' and picture.size == (2400, 3200)
            watermarked = picture.convert('RGB')
        plain = Image.open(stored).convert('RGB')
        # The watermark is in the lower right corner; the number's corner is left as it was.
        assert watermarked.crop((1800, 3000, 2400, 3200)).getextrema() != plain.crop((1800, 3000, 2400, 3200)).getextrema()
        corner = watermarked.crop((0, 3000, 400, 3200)).getextrema()
        assert all(high - low < 12 for low, high in corner)

        # The default stays as before: 1600 px with the number.
        client.post(url, json={'slot_ids': [slot]})
        with Image.open(folder / '01.jpg') as picture:
            assert max(picture.size) == 1600
