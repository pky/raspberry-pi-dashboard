"""weather_collector が OpenWeatherMap の API キーをログに出さないことを確かめる"""

import logging
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))

import weather_collector  # noqa: E402

FAKE_APPID = 'fake-appid-for-test'


def _make_collector(monkeypatch, tmp_path):
    monkeypatch.setattr(weather_collector.Config, 'OPENWEATHERMAP_API_KEY', FAKE_APPID)
    collector = weather_collector.WeatherCollector()
    collector.output_file = str(tmp_path / 'weather_data.json')
    return collector


def test_start_log_and_url_do_not_contain_api_key(monkeypatch, tmp_path, caplog):
    collector = _make_collector(monkeypatch, tmp_path)
    calls = {}

    class _Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {'list': []}

    def fake_get(url, params=None, timeout=None):
        calls['url'] = url
        calls['params'] = params
        return _Response()

    monkeypatch.setattr(weather_collector.requests, 'get', fake_get)

    with caplog.at_level(logging.INFO, logger='weather_collector'):
        collector._fetch_forecast_data()

    assert FAKE_APPID not in calls['url']
    assert calls['params']['appid'] == FAKE_APPID
    assert FAKE_APPID not in caplog.text


def test_error_log_masks_api_key_in_exception_message(monkeypatch, tmp_path, caplog):
    collector = _make_collector(monkeypatch, tmp_path)

    def fake_get(url, params=None, timeout=None):
        # requests の HTTPError は params を展開した完全な URL をメッセージに含む
        full_url = requests.Request('GET', url, params=params).prepare().url
        raise requests.exceptions.HTTPError(
            f'401 Client Error: Unauthorized for url: {full_url}'
        )

    monkeypatch.setattr(weather_collector.requests, 'get', fake_get)

    with caplog.at_level(logging.INFO, logger='weather_collector'):
        result = collector._fetch_forecast_data()

    assert result is None
    assert 'API呼び出しエラー' in caplog.text
    assert 'appid=***' in caplog.text
    assert FAKE_APPID not in caplog.text
