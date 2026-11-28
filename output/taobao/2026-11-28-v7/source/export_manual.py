"""Export the compact manual and its images using an installed Chromium browser."""

import asyncio
import base64
import io
import itertools
import json
import re
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path

from PIL import Image
from websockets.asyncio.client import connect


BASE = Path(__file__).resolve().parents[1]


async def export(browser_path, profile):
    browser = subprocess.Popen([str(browser_path), '--headless', '--no-sandbox', '--disable-gpu',
                                '--allow-file-access-from-files', '--remote-debugging-port=0',
                                f'--user-data-dir={profile}', 'about:blank'],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        port_file = Path(profile) / 'DevToolsActivePort'
        for attempt in range(100):
            if port_file.exists():
                break
            if browser.poll() is not None:
                raise RuntimeError('Chromium exited before starting the export')
            await asyncio.sleep(.1)
        else:
            raise TimeoutError('Chromium did not start within 10 seconds')
        port = int(port_file.read_text().splitlines()[0])
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/json/list', timeout=10) as response:
            tabs = json.load(response)
        tab = next(tab for tab in tabs if tab['type'] == 'page')
        async with connect(tab['webSocketDebuggerUrl'], max_size=None) as websocket:
            identifiers = itertools.count(1)

            async def command(method, params=None):
                identifier = next(identifiers)
                await websocket.send(json.dumps({'id': identifier, 'method': method, 'params': params or {}}))
                while True:
                    message = json.loads(await asyncio.wait_for(websocket.recv(), timeout=120))
                    if message.get('id') == identifier:
                        if 'error' in message:
                            raise RuntimeError(message['error'])
                        return message.get('result', {})

            async def evaluate(expression):
                result = await command('Runtime.evaluate', {'expression': expression, 'awaitPromise': True,
                                                            'returnByValue': True})
                if 'exceptionDetails' in result:
                    raise RuntimeError(result['exceptionDetails'])
                return result['result'].get('value')

            await command('Emulation.setDeviceMetricsOverride', {'width': 794, 'height': 1123,
                                                                 'deviceScaleFactor': 200 / 96, 'mobile': False})
            await command('Emulation.setEmulatedMedia', {'media': 'print'})
            await command('Page.navigate', {'url': (BASE / 'source/manual.html').as_uri()})
            for attempt in range(100):
                if await evaluate('document.readyState === "complete"'):
                    break
                await asyncio.sleep(.1)
            else:
                raise TimeoutError('Manual page did not finish loading')
            await evaluate('document.fonts.ready.then(() => true)')
            await evaluate('Promise.all(Array.from(document.images, image => image.decode())).then(() => true)')
            layout = await evaluate('''(() => {
                const grid = document.querySelector('.styles');
                const footer = grid.parentElement.querySelector('.foot');
                return {cards: grid.children.length,
                    overlaps: grid.getBoundingClientRect().bottom > footer.getBoundingClientRect().top,
                    pages: Array.from(document.querySelectorAll('.page'), page => {
                        const rect = page.getBoundingClientRect();
                        return {x: rect.x, y: rect.y, width: rect.width, height: rect.height, scale: 1};
                    })};
            })()''')
            if layout['cards'] != 9 or len(layout['pages']) != 3 or layout['overlaps']:
                raise ValueError(f'Invalid manual layout: {layout}')
            result = await command('Page.printToPDF', {'preferCSSPageSize': True, 'printBackground': True,
                                                       'displayHeaderFooter': False,
                                                       'marginTop': 0, 'marginBottom': 0, 'marginLeft': 0, 'marginRight': 0})
            pdf = base64.b64decode(result['data'])
            if len(re.findall(rb'/Type\s*/Page\b', pdf)) != 3:
                raise ValueError('The exported PDF must contain exactly three pages')
            pictures = []
            for clip in layout['pages']:
                result = await command('Page.captureScreenshot', {'format': 'png', 'clip': clip,
                                                                   'captureBeyondViewport': True})
                pictures.append(Image.open(io.BytesIO(base64.b64decode(result['data']))).convert('RGB'))
            return pdf, pictures
    finally:
        browser.terminate()
        browser.wait(timeout=10)


def run():
    installed = shutil.which('chromium') or shutil.which('chromium-browser') or shutil.which('google-chrome')
    candidates = [Path(installed)] if installed else sorted(
        (Path.home() / '.cache/ms-playwright').glob('chromium-*/chrome-linux64/chrome'), reverse=True)
    if not candidates:
        raise FileNotFoundError('Install Chromium or a Playwright Chromium browser before exporting')
    with tempfile.TemporaryDirectory(prefix='vowframe-manual-', ignore_cleanup_errors=True) as profile:
        pdf, pictures = asyncio.run(export(candidates[0], profile))
    (BASE / '商品说明书.pdf').write_bytes(pdf)
    target = BASE / '商品说明书图片'
    target.mkdir(exist_ok=True)
    for index, picture in enumerate(pictures):
        picture.save(target / f'第{index + 1}页.png', optimize=True)
    pictures[2].save(BASE / '风格选择图.jpg', quality=95, subsampling=0, optimize=True)
    combined = Image.new('RGB', (pictures[0].width, sum(picture.height for picture in pictures)), '#FAF8F5')
    offset = 0
    for picture in pictures:
        combined.paste(picture, (0, offset))
        offset += picture.height
    combined.save(target / '商品说明书长图.png', optimize=True)
    combined.save(target / '商品说明书长图.jpg', quality=94, subsampling=0, optimize=True)
    for name in ('第4页.png', '第5页.png'):
        (target / name).unlink(missing_ok=True)
    print('Exported: 3 manual pages, 9 styles on one page, standalone style menu, combined images')


if __name__ == '__main__':
    run()
