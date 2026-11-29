"""火山引擎视觉智能 x2 super-resolution (lens_vida_nnsr, 2026-11-28).

Unlike Ark, the visual service has no Bearer key: every request is signed with an access key / secret key pair
(Volcengine's HMAC-SHA256 "V4" scheme, region cn-north-1, service cv). The signing is written out here instead of
pulling in the official SDK, because it is a few lines and the SDK would be one more dependency for one call.

The picture limits are the service's: width 50-2128, height 50-4064, at most 5 MB. A picture outside them is refused
before anything is sent; it is never shrunk first, because shrinking then enlarging gains no sharpness.
"""

import base64
import binascii
import hashlib
import hmac
import io
import json
import logging
import socket
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from PIL import Image

from .api88 import retry_after_seconds
from .config import Config
from .generator import GeneratorError, OutcomeKind
from .storage import outgoing_image

logger = logging.getLogger(__name__)

REQ_KEY = 'lens_vida_nnsr'
ACTION, VERSION = 'CVProcess', '2022-08-31'
REGION, SERVICE = 'cn-north-1', 'cv'
MAX_BYTES = 5 * 1024 * 1024
WIDTH_RANGE, HEIGHT_RANGE = (50, 2128), (50, 4064)
SUCCESS_CODE = 10000
# The service's own QPS / concurrency limit codes; HTTP 429 is handled as well.
RATE_LIMIT_CODES = {50429, 50430}

NO_KEY_MESSAGE = '没有配置火山引擎视觉服务的密钥：在 backend/config.local.json 里填写 volc_access_key 和 volc_secret_key 后重启后端'
AUTH_MESSAGE = '火山引擎视觉服务的 Access Key 无效、无权限或余额不足，请检查本地配置和账户'
REJECTED_MESSAGE = '超分请求未通过服务审核或参数无效，请更换图片后重试'
SERVICE_MESSAGE = '火山引擎视觉服务暂时异常，请稍后重试'
NO_IMAGE_MESSAGE = '超分服务没有返回图片，请重试'
UNKNOWN_OUTCOME_MESSAGE = '超分服务连接中断，结果无法确认，可能已经扣费。重新超分可能产生额外费用'


def _hmac(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode(), hashlib.sha256).digest()


def sign_request(access_key: str, secret_key: str, *, host: str, query: str, body: bytes, now: datetime) -> dict:
    """The headers of a signed POST to the service root. `query` is already sorted and percent-encoded."""
    x_date = now.strftime('%Y%m%dT%H%M%SZ')
    day = x_date[:8]
    content_type = 'application/json'
    body_hash = hashlib.sha256(body).hexdigest()
    signed_headers = 'content-type;host;x-content-sha256;x-date'
    canonical = '\n'.join([
        'POST', '/', query,
        f'content-type:{content_type}\nhost:{host}\nx-content-sha256:{body_hash}\nx-date:{x_date}\n',
        signed_headers, body_hash])
    scope = f'{day}/{REGION}/{SERVICE}/request'
    to_sign = '\n'.join(['HMAC-SHA256', x_date, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    key = _hmac(_hmac(_hmac(_hmac(secret_key.encode(), day), REGION), SERVICE), 'request')
    signature = hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest()
    return {
        'Content-Type': content_type,
        'Host': host,
        'X-Date': x_date,
        'X-Content-Sha256': body_hash,
        'Authorization': f'HMAC-SHA256 Credential={access_key}/{scope}, SignedHeaders={signed_headers}, Signature={signature}',
    }


def limit_problem(content: bytes) -> str | None:
    """Why the service cannot take this picture, or None when it can."""
    if len(content) > MAX_BYTES:
        return f'图片 {len(content) / 1024 / 1024:.1f}MB，超出超分接口 5MB 的限制'
    try:
        with Image.open(io.BytesIO(content)) as image:
            width, height = image.size
    except (OSError, Image.DecompressionBombError):
        return '无法读取图片尺寸，请检查文件'
    if not WIDTH_RANGE[0] <= width <= WIDTH_RANGE[1] or not HEIGHT_RANGE[0] <= height <= HEIGHT_RANGE[1]:
        return (f'图片 {width}×{height} 超出超分接口的限制：宽 {WIDTH_RANGE[0]}–{WIDTH_RANGE[1]}，'
                f'长 {HEIGHT_RANGE[0]}–{HEIGHT_RANGE[1]}')
    return None


class VolcUpscaler:
    """x2 super-resolution through 火山引擎视觉智能. Needs config.volc_access_key / volc_secret_key."""

    def __init__(self, config: Config, *, transport: httpx.BaseTransport | None = None, clock=None):
        if not config.volc_access_key.strip() or not config.volc_secret_key.strip():
            raise ValueError(NO_KEY_MESSAGE)
        url = urlsplit(config.volc_visual_base_url)
        if url.scheme not in ('http', 'https') or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError('volc_visual_base_url 必须是有效的 HTTP(S) 地址，不能包含凭据、查询参数或片段')
        self._config = config
        self._transport = transport
        self._host = url.netloc
        self._url = f'{url.scheme}://{url.netloc}/'
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def _redact(self, value: object) -> str:
        text = str(value)
        for secret in (self._config.volc_secret_key, self._config.volc_access_key):
            text = text.replace(secret, '[REDACTED]')
        return text

    def _log_error(self, response: httpx.Response):
        # Never log headers (the signature) and never the request body (the whole picture).
        logger.warning('火山引擎超分 HTTP %s: %s', response.status_code, self._redact(response.text)[:2000])

    def upscale(self, image: Path) -> bytes:
        """The picture enlarged x2. Raises GeneratorError; an outcome that may have been billed is UNKNOWN_OUTCOME
        and is never resent by this class."""
        try:
            # Metadata (GPS, capture time, device) never leaves the machine, as with every other service.
            _, content, _ = outgoing_image(image)
        except (OSError, ValueError, Image.DecompressionBombError):
            raise GeneratorError(OutcomeKind.NOT_SENT, '无法读取图片，请检查文件后重试') from None
        problem = limit_problem(content)
        if problem:
            raise GeneratorError(OutcomeKind.NOT_SENT, problem, error_code='size_unsupported')

        body = json.dumps({'req_key': REQ_KEY, 'binary_data_base64': [base64.b64encode(content).decode()],
                           'return_url': False}).encode()
        query = f'Action={ACTION}&Version={VERSION}'
        headers = sign_request(self._config.volc_access_key, self._config.volc_secret_key,
                               host=self._host, query=query, body=body, now=self._clock())
        started = time.monotonic()
        with httpx.Client(transport=self._transport, timeout=self._config.timeout, follow_redirects=False,
                          trust_env=False) as client:
            try:
                response = client.post(f'{self._url}?{query}', content=body, headers=headers)
            except (httpx.ConnectError, httpx.ConnectTimeout, socket.gaierror):
                # Only a failed connection proves nothing was sent.
                raise GeneratorError(OutcomeKind.NOT_SENT) from None
            except (httpx.RequestError, httpx.StreamError, httpx.InvalidURL, OSError) as exc:
                logger.warning('火山引擎超分 transport failure elapsed=%.3f %s: %s', time.monotonic() - started,
                               type(exc).__name__, self._redact(exc))
                raise GeneratorError(OutcomeKind.UNKNOWN_OUTCOME, UNKNOWN_OUTCOME_MESSAGE,
                                     error_code='unknown_outcome') from None
        return self._picture(response)

    def _picture(self, response: httpx.Response) -> bytes:
        try:
            payload = response.json()
        except ValueError:
            payload = None
        code = payload.get('code') if isinstance(payload, dict) else None
        if not response.is_success or code != SUCCESS_CODE:
            self._log_error(response)
            if response.status_code in (401, 403):
                raise GeneratorError(OutcomeKind.AUTH_OR_QUOTA, AUTH_MESSAGE)
            if response.status_code == 429 or code in RATE_LIMIT_CODES:
                raise GeneratorError(OutcomeKind.RATE_LIMITED, retry_after=retry_after_seconds(response.headers.get('Retry-After')))
            if response.status_code in (502, 504):
                raise GeneratorError(OutcomeKind.UNKNOWN_OUTCOME, UNKNOWN_OUTCOME_MESSAGE, error_code='unknown_outcome')
            raise GeneratorError(OutcomeKind.REJECTED, SERVICE_MESSAGE if response.status_code >= 500 else REJECTED_MESSAGE)
        try:
            data = base64.b64decode(payload['data']['binary_data_base64'][0], validate=True)
        except (KeyError, IndexError, TypeError, ValueError, binascii.Error):
            raise GeneratorError(OutcomeKind.REJECTED, NO_IMAGE_MESSAGE) from None
        if not data:
            raise GeneratorError(OutcomeKind.REJECTED, NO_IMAGE_MESSAGE)
        return data
