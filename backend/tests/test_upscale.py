"""火山引擎 x2 超分 (2026-11-28): signing, the request, picture limits and error classes, without network access."""

import base64
import io
import json
import logging
from dataclasses import replace
from datetime import datetime, timezone

import httpx
import pytest
from PIL import Image

from app.config import Config, load_config
from app.generator import GeneratorError, OutcomeKind
from app.upscale import VolcUpscaler, limit_problem, sign_request

AK, SK = 'AKTEST-access-key', 'sk-volc-unit-test-secret-never-log'
NOW = datetime(2026, 11, 28, 8, 30, 15, tzinfo=timezone.utc)


def png(width, height):
    output = io.BytesIO()
    Image.new('RGB', (width, height), 'white').save(output, 'PNG')
    return output.getvalue()


def upscaler(tmp_path, handler):
    config = Config(tmp_path / 'data', 1, 'mock', 0, volc_access_key=AK, volc_secret_key=SK)
    return VolcUpscaler(config, transport=httpx.MockTransport(handler), clock=lambda: NOW)


def photo(tmp_path, width=200, height=300):
    path = tmp_path / 'p.png'
    path.write_bytes(png(width, height))
    return path


def ok(content):
    return httpx.Response(200, json={'code': 10000, 'data': {'binary_data_base64': [base64.b64encode(content).decode()]}})


def test_the_request_is_a_signed_cvprocess_post_with_one_base64_picture(tmp_path):
    seen = []
    result = png(400, 600)

    def handler(request):
        seen.append(request)
        return ok(result)

    assert upscaler(tmp_path, handler).upscale(photo(tmp_path)) == result
    request = seen[0]
    assert request.method == 'POST'
    assert str(request.url) == 'https://visual.volcengineapi.com/?Action=CVProcess&Version=2022-08-31'
    body = json.loads(request.content)
    assert body['req_key'] == 'lens_vida_nnsr' and body['return_url'] is False and 'logo_info' not in body
    assert len(body['binary_data_base64']) == 1
    sent = Image.open(io.BytesIO(base64.b64decode(body['binary_data_base64'][0])))
    assert sent.size == (200, 300)
    assert request.headers['X-Date'] == '20261128T083015Z'
    auth = request.headers['Authorization']
    assert auth.startswith(f'HMAC-SHA256 Credential={AK}/20261128/cn-north-1/cv/request, '
                           'SignedHeaders=content-type;host;x-content-sha256;x-date, Signature=')
    assert SK not in auth


def test_the_signature_follows_the_v4_steps_and_depends_on_every_input():
    kwargs = dict(host='visual.volcengineapi.com', query='Action=CVProcess&Version=2022-08-31', body=b'{}', now=NOW)
    first = sign_request(AK, SK, **kwargs)['Authorization']
    assert first == sign_request(AK, SK, **kwargs)['Authorization']
    # Recompute independently from the documented steps.
    import hashlib, hmac
    body_hash = hashlib.sha256(b'{}').hexdigest()
    canonical = ('POST\n/\nAction=CVProcess&Version=2022-08-31\n'
                 f'content-type:application/json\nhost:visual.volcengineapi.com\nx-content-sha256:{body_hash}\n'
                 'x-date:20261128T083015Z\n\ncontent-type;host;x-content-sha256;x-date\n' + body_hash)
    to_sign = 'HMAC-SHA256\n20261128T083015Z\n20261128/cn-north-1/cv/request\n' + hashlib.sha256(canonical.encode()).hexdigest()
    key = SK.encode()
    for part in ('20261128', 'cn-north-1', 'cv', 'request'):
        key = hmac.new(key, part.encode(), hashlib.sha256).digest()
    assert first.endswith('Signature=' + hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest())
    for changed in (dict(body=b'{ }'), dict(query='Action=Other&Version=2022-08-31'),
                    dict(now=datetime(2026, 11, 28, 8, 30, 16, tzinfo=timezone.utc))):
        assert sign_request(AK, SK, **{**kwargs, **changed})['Authorization'] != first
    assert sign_request(AK, 'another-secret', **kwargs)['Authorization'] != first


@pytest.mark.parametrize('size,fits', [((50, 50), True), ((2128, 4064), True), ((49, 100), False), ((100, 49), False),
                                       ((2129, 100), False), ((100, 4065), False)])
def test_picture_limits_are_the_documented_ranges(size, fits):
    assert (limit_problem(png(*size)) is None) is fits


def test_a_picture_over_5mb_or_unreadable_is_refused():
    assert '5MB' in limit_problem(b'0' * (5 * 1024 * 1024 + 1))
    assert limit_problem(b'not a picture')


def test_a_picture_outside_the_limits_sends_nothing(tmp_path):
    def handler(request):
        raise AssertionError('nothing should be sent')

    with pytest.raises(GeneratorError) as raised:
        upscaler(tmp_path, handler).upscale(photo(tmp_path, 2200, 300))
    assert raised.value.kind == OutcomeKind.NOT_SENT and raised.value.error_code == 'size_unsupported'
    assert '2200×300' in raised.value.message


@pytest.mark.parametrize('response,kind', [
    (httpx.Response(401, json={'ResponseMetadata': {}}), OutcomeKind.AUTH_OR_QUOTA),
    (httpx.Response(403, text='denied'), OutcomeKind.AUTH_OR_QUOTA),
    (httpx.Response(429, headers={'Retry-After': '3'}, text='slow'), OutcomeKind.RATE_LIMITED),
    (httpx.Response(200, json={'code': 50429, 'message': 'QPS limit'}), OutcomeKind.RATE_LIMITED),
    (httpx.Response(504, text='timeout'), OutcomeKind.UNKNOWN_OUTCOME),
    (httpx.Response(400, json={'code': 50411, 'message': 'bad'}), OutcomeKind.REJECTED),
    (httpx.Response(500, text='oops'), OutcomeKind.REJECTED),
    (httpx.Response(200, json={'code': 60001, 'message': 'x'}), OutcomeKind.REJECTED),
    (httpx.Response(200, text='<html>'), OutcomeKind.REJECTED),
    (httpx.Response(200, json={'code': 10000, 'data': {'binary_data_base64': []}}), OutcomeKind.REJECTED),
    (httpx.Response(200, json={'code': 10000, 'data': {'binary_data_base64': ['@@not base64@@']}}), OutcomeKind.REJECTED),
])
def test_each_failure_has_its_outcome_class(tmp_path, response, kind):
    with pytest.raises(GeneratorError) as raised:
        upscaler(tmp_path, lambda request: response).upscale(photo(tmp_path))
    assert raised.value.kind == kind
    if kind == OutcomeKind.RATE_LIMITED and response.status_code == 429:
        assert raised.value.retry_after == 3


def test_connection_failure_is_not_sent_but_a_dropped_response_is_unknown(tmp_path):
    def refuse(request):
        raise httpx.ConnectError('refused')

    def drop(request):
        raise httpx.ReadError('reset')

    with pytest.raises(GeneratorError) as not_sent:
        upscaler(tmp_path, refuse).upscale(photo(tmp_path))
    assert not_sent.value.kind == OutcomeKind.NOT_SENT
    with pytest.raises(GeneratorError) as unknown:
        upscaler(tmp_path, drop).upscale(photo(tmp_path))
    assert unknown.value.kind == OutcomeKind.UNKNOWN_OUTCOME


def test_keys_never_reach_the_log(tmp_path, caplog):
    echo = httpx.Response(400, json={'message': f'bad key {AK} / {SK}'})
    with caplog.at_level(logging.DEBUG), pytest.raises(GeneratorError):
        upscaler(tmp_path, lambda request: echo).upscale(photo(tmp_path))
    assert AK not in caplog.text and SK not in caplog.text and '[REDACTED]' in caplog.text


def test_missing_keys_or_a_bad_url_are_refused_at_construction(tmp_path):
    base = Config(tmp_path / 'data', 1, 'mock', 0)
    with pytest.raises(ValueError, match='volc_access_key'):
        VolcUpscaler(base)
    with pytest.raises(ValueError, match='volc_secret_key'):
        VolcUpscaler(replace(base, volc_access_key=AK))
    with pytest.raises(ValueError, match='volc_visual_base_url'):
        VolcUpscaler(replace(base, volc_access_key=AK, volc_secret_key=SK, volc_visual_base_url='https://u:p@host/?a=b'))


def test_the_keys_load_from_the_local_config_and_stay_out_of_repr(tmp_path, monkeypatch):
    path = tmp_path / 'config.json'
    path.write_text(json.dumps({'volc_access_key': AK, 'volc_secret_key': SK}), encoding='utf-8')
    monkeypatch.setenv('VOWFRAME_LOCAL_CONFIG', str(path))
    config = load_config()
    assert (config.volc_access_key, config.volc_secret_key) == (AK, SK)
    assert config.volc_visual_base_url == 'https://visual.volcengineapi.com'
    assert AK not in repr(config) and SK not in repr(config)
