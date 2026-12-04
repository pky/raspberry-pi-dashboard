"""weather_logic が OpenWeatherMap の API キーをログと URL に出さないことを確かめる"""

import logging
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from logic import weather_logic  # noqa: E402

FAKE_APPID = 'fake-appid-for-test'


def _make_logic(monkeypatch, tmp_path):
    monkeypatch.setattr(weather_logic.WeatherLogic, '_load_api_key', lambda self: FAKE_APPID)
    logic = weather_logic.WeatherLogic()
    logic.cache_file = str(tmp_path / 'weather_cache.json')
    return logic


def test_request_url_does_not_contain_api_key(monkeypatch, tmp_path):
    logic = _make_logic(monkeypatch, tmp_path)
    calls = []

    def fake_get(url, params=None, timeout=None):
        calls.append({'url': url, 'params': params})
        raise requests.exceptions.ConnectionError('stop after recording the call')

    monkeypatch.setattr(weather_logic.requests, 'get', fake_get)

    logic.get_weather_data()

    assert calls
    for call in calls:
        assert FAKE_APPID not in call['url']
        assert call['params']['appid'] == FAKE_APPID


def test_error_log_masks_api_key_in_exception_message(monkeypatch, tmp_path, caplog):
    logic = _make_logic(monkeypatch, tmp_path)

    def fake_get(url, params=None, timeout=None):
        # requests の HTTPError は params を展開した完全な URL をメッセージに含む
        full_url = requests.Request('GET', url, params=params).prepare().url
        raise requests.exceptions.HTTPError(
            f'401 Client Error: Unauthorized for url: {full_url}'
        )

    monkeypatch.setattr(weather_logic.requests, 'get', fake_get)

    with caplog.at_level(logging.INFO, logger=weather_logic.logger.name):
        result = logic.get_weather_data()

    assert result['current']['description'] == 'データ取得エラー'
    assert 'API呼び出しエラー' in caplog.text
    assert 'appid=***' in caplog.text
    assert FAKE_APPID not in caplog.text
