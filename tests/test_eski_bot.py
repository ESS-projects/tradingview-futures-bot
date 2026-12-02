import asyncio
import types

import pandas as pd

ALANLAR = {"half": 0, "price": 1, "Macd": 1, "Macd1": 2, "Macd2": 3, "Rsi": 50, "Rsi1": 51, "Rsi2": 52,
           "volume": 10, "volume1": 11, "volume2": 12}


def gonder(bot, event, **ek):
    return bot.test.post("/webhook?key=test_key", json={**ALANLAR, "event": event, **ek})


def excel_pozisyon():
    return int(pd.read_excel("pozisyonlar_kayit.xlsx", header=None).iloc[0, 7])


def test_yanlis_key(bot):
    assert bot.test.post("/webhook?key=yanlis", json={"event": "super_long_signal-BTC", "half": 0}).status_code == 403
    assert bot.client.emirler == []


def test_json_olmayan_istek(bot):
    assert bot.test.post("/webhook?key=test_key", data="merhaba", content_type="text/plain").status_code == 200


def test_long_ac_yarim_kapa_tam_kapa(bot):
    gonder(bot, "super_long_signal-BTC")
    assert excel_pozisyon() == 1 and bot.client.pozisyonlar["BTCUSDT"] == 0.009
    gonder(bot, "super_long_close-BTC", half=1)
    assert excel_pozisyon() == 1 and bot.client.pozisyonlar["BTCUSDT"] == 0.005
    gonder(bot, "super_long_close-BTC")
    assert excel_pozisyon() == 0 and bot.client.pozisyonlar["BTCUSDT"] == 0


def test_indikatorler_sifir_veya_yok(bot):
    assert gonder(bot, "super_short_signal-ETH", Macd=0, Rsi=0, volume=0).status_code == 200
    r = bot.test.post("/webhook?key=test_key", json={"event": "super_short_close-ETH", "half": 0})
    assert r.status_code == 200 and excel_pozisyon() == 0


def test_switch(bot):
    gonder(bot, "super_long_signal-ETH")
    gonder(bot, "super_short_signal-BTC")
    assert excel_pozisyon() == 3
    assert bot.client.pozisyonlar == {"BTCUSDT": -0.009, "ETHUSDT": 0}


def test_acik_pozisyon_varken_yeni_sinyal(bot):
    gonder(bot, "super_long_signal-BTC")
    gonder(bot, "super_long_signal-BTC")
    assert bot.client.pozisyonlar["BTCUSDT"] == 0.009


def test_telegram_hatasi_cift_pozisyon_acmaz(bot, monkeypatch):
    def patla(self, chat_id, text):
        raise ConnectionError("telegram yok")
    monkeypatch.setattr(bot.telebot.TeleBot, "send_message", patla)
    assert gonder(bot, "super_short_signal-BTC").status_code == 200
    gonder(bot, "super_short_signal-BTC")
    assert excel_pozisyon() == 3 and bot.client.pozisyonlar["BTCUSDT"] == -0.009


def test_binance_reddederse_pozisyon_acik_sayilmaz(bot):
    bot.client.hata = True
    gonder(bot, "super_long_signal-BTC")
    assert excel_pozisyon() == 0


def test_yeniden_baslatinca_kapama(bot):
    gonder(bot, "super_long_signal-BTC")
    bot.Long_fiyat = bot.Short_fiyat = None
    bot.client.fiyat["BTCUSDT"] = "110000"
    assert gonder(bot, "super_long_close-BTC").status_code == 200
    assert excel_pozisyon() == 0
    assert "+10.0%" in pd.read_excel("pozisyonlar_kayit.xlsx", header=None).iloc[2, 4]


def test_telegram_stop_cont(bot, tg):
    gonder(bot, "super_long_signal-BTC")
    asyncio.run(tg.continue_command(None, None))
    assert tg.mesajlar[-1] == "Bot zaten çalışıyor."
    asyncio.run(tg.stop_command(None, None))
    asyncio.run(tg.stop_command(None, None))
    assert excel_pozisyon() == 5
    gonder(bot, "super_short_signal-ETH")
    assert bot.client.pozisyonlar["ETHUSDT"] == 0
    asyncio.run(tg.continue_command(None, None))
    assert excel_pozisyon() == 1


def test_telegram_close_ve_set(bot, tg):
    gonder(bot, "super_long_signal-BTC")
    asyncio.run(tg.close_all_command(None, None))
    assert bot.client.pozisyonlar["BTCUSDT"] == 0 and excel_pozisyon() == 0
    cevaplar = []

    async def cevap(text):
        cevaplar.append(text)
    update = types.SimpleNamespace(message=types.SimpleNamespace(reply_text=cevap))
    asyncio.run(tg.set_value(update, types.SimpleNamespace(args=["2"])))
    assert excel_pozisyon() == 2
    asyncio.run(tg.set_value(update, types.SimpleNamespace(args=["9"])))
    assert excel_pozisyon() == 2 and "0 ile 4" in cevaplar[-1]


def test_telegram_botu_kayitlari_silmez(bot, tg):
    gonder(bot, "super_long_signal-BTC")
    asyncio.run(tg.stop_command(None, None))
    assert pd.read_excel("pozisyonlar_kayit.xlsx", header=None).iloc[1, 0] == "++BTC LONG++"


def test_eksik_ayar_ve_excel_olusturma(tmp_path, monkeypatch):
    import importlib.util
    import shutil
    from pathlib import Path

    import binance.client
    import pytest
    kok = Path(__file__).resolve().parent.parent
    dosya = kok / "eski" / "ESS_TRADING_2.7.py"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: None)
    for ad in ["BINANCE_API_KEY", "BINANCE_API_SECRET", "WEBHOOK_KEY"]:
        monkeypatch.delenv(ad, raising=False)
    with pytest.raises(SystemExit):
        spec = importlib.util.spec_from_file_location("eksik", dosya)
        spec.loader.exec_module(importlib.util.module_from_spec(spec))

    from conftest import SahteBinance
    monkeypatch.setattr(binance.client, "Client", SahteBinance)
    for ad in ["BINANCE_API_KEY", "BINANCE_API_SECRET", "WEBHOOK_KEY"]:
        monkeypatch.setenv(ad, "x")
    shutil.copy(kok / "ornek_pozisyonlar_kayit.xlsx", tmp_path)
    spec = importlib.util.spec_from_file_location("tam", dosya)
    spec.loader.exec_module(importlib.util.module_from_spec(spec))
    assert (tmp_path / "pozisyonlar_kayit.xlsx").exists()


def test_pine_mesaji(bot):
    # tradingview/ess_sinyal.pine'in ürettiği mesajla aynı biçim (ilk mumlarda NaN gelebilir)
    mesaj = ('{"event": "super_long_signal-BTC", "half": 0, "price": 97000.5, "Macd": 12.3, "Macd1": 10.1, '
             '"Macd2": NaN, "Rsi": 55.2, "Rsi1": 50.1, "Rsi2": NaN, "volume": 120.5, "volume1": 98, "volume2": NaN}')
    r = bot.test.post("/webhook?key=test_key", data=mesaj, content_type="application/json")
    assert r.status_code == 200 and excel_pozisyon() == 1
