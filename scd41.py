"""
SCD41 CO2/温湿度センサー (I2C 0x62) の読み取りラッパー

用途: SHT35 (I2C 0x44) が読めない時の温度・湿度フォールバック。
      SHT35 が復活すれば自動的に SHT35 がメインに戻る（sensor.py 側で制御）。

設計:
- single-shot 測定を使用。cron/API の単発・短命プロセスでも状態を持たずに読める
  （周期測定モードのような常駐前提が不要）。SCD41 のみ single-shot 対応。
- センサー未接続でも例外を投げず、available=False / read()=None を返す。
- CO2 は本モジュールでは扱わない（CO2 は MH-Z19E が担当）。必要になれば
  measure_single_shot() で CO2 も取得可能。
"""
import time
import logging
from typing import Optional, Dict

logger = logging.getLogger(__name__)

try:
    import board
    import adafruit_scd4x
    SCD41_AVAILABLE = True
except ImportError as e:
    SCD41_AVAILABLE = False
    logger.warning(f"SCD41 libraries not available: {e}. SCD41 fallback disabled.")


class SCD41Sensor:
    """SCD41 (I2C 0x62) からの温度・湿度読み取り。SHT35 フォールバック用。"""

    # データ待ちの上限（rht-only は datasheet 上 ~50ms、余裕を見て 2s）
    _DATA_READY_TIMEOUT_S = 2.0

    # 温度オフセット(°C)。既定4°Cは連続測定の自己発熱前提で、single-shotでは
    # 引きすぎて温度が低く・湿度が高く出る。実測較正の結果 0.0 が基準計と一致。
    # 新SHT35到着後に精密再較正する場合はここを調整する。
    _TEMPERATURE_OFFSET_C = 0.0

    def __init__(self, temperature_offset: float = _TEMPERATURE_OFFSET_C):
        self.sensor = None
        self._temperature_offset = temperature_offset
        self._init_sensor()

    def _init_sensor(self):
        if not SCD41_AVAILABLE:
            logger.info("SCD41: ライブラリ未導入のためフォールバック無効")
            return
        try:
            i2c = board.I2C()
            sensor = adafruit_scd4x.SCD4X(i2c)
            # 前プロセスが周期測定を開始したまま終了していると single-shot が失敗する。
            # 念のため停止してアイドル状態にする。
            try:
                sensor.stop_periodic_measurement()
            except Exception:
                pass
            # 温度オフセットを較正値に設定（アイドル時のみ設定可）。
            # EEPROMのpersistには依存せず、毎回コードで確定的に適用する。
            try:
                sensor.temperature_offset = self._temperature_offset
            except Exception as e:
                logger.warning(f"SCD41 temperature_offset 設定失敗: {e}")
            self.sensor = sensor
            logger.info(
                f"SCD41 sensor initialized on I2C 0x62 (SHT35 fallback, "
                f"temp_offset={self._temperature_offset}°C)"
            )
        except Exception as e:
            self.sensor = None
            logger.warning(f"SCD41 initialization failed (未接続の可能性): {e}")

    @property
    def available(self) -> bool:
        return self.sensor is not None

    def read(self) -> Optional[Dict[str, float]]:
        """
        温度・湿度を single-shot で1回測定する。

        Returns:
            {'temperature': float, 'humidity': float} または取得失敗時 None
        """
        if self.sensor is None:
            return None
        try:
            # 温湿度のみの single-shot（高速）。CO2 は測らない。
            self.sensor.measure_single_shot_rht_only()

            # 測定完了(data_ready)を待つ。data_ready でないと .temperature は
            # キャッシュ値を返してしまうため、必ずポーリングする。
            deadline = time.monotonic() + self._DATA_READY_TIMEOUT_S
            while not self.sensor.data_ready:
                if time.monotonic() > deadline:
                    logger.warning("SCD41: data_ready タイムアウト")
                    return None
                time.sleep(0.02)

            temperature = self.sensor.temperature
            humidity = self.sensor.relative_humidity

            if temperature is None or humidity is None:
                return None
            # 妥当性チェック（室内の現実的範囲を大きく外れたら無効）
            if not (-40 <= temperature <= 125 and 0 <= humidity <= 100):
                logger.warning(f"SCD41 異常値: T={temperature}°C, H={humidity}%")
                return None

            return {
                'temperature': round(float(temperature), 1),
                'humidity': round(float(humidity), 1),
            }
        except Exception as e:
            logger.warning(f"SCD41 read error: {e}")
            return None
