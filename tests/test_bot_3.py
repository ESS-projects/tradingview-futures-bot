import asyncio
import types

import openpyxl

from conftest import SahteTelebot


def gonder(bot, event, coin="SOL", exchange="binance", **ek):
    veri = {"event": event, "half": 0, "price": 0, "Macd": 1, "Rsi": 50, "volume": 10, **ek}
    if coin is not None:
        veri["coin"] = coin
    if exchange is not None:
        veri["exchange"] = exchange
    return bot.test.post("/webhook?key=test_key", json=veri)


def excel(satir=0, sutun=7):
    return str(openpyxl.load_workbook("pozisyonlar_kayit.xlsx").active.cell(row=satir + 1, column=sutun + 1).value)


def test_coin_ve_borsa_zorunlu(bot3):
    assert gonder(bot3, "super_long_signal", coin=None).status_code == 400
    assert gonder(bot3, "super_long_signal", exchange=None).status_code == 400
    assert bot3.borsalar == {}


def test_olmayan_borsa_coin_ve_anahtar(bot3):
    assert gonder(bot3, "super_long_signal", exchange="boyle_borsa_yok").status_code == 400
    assert gonder(bot3, "super_long_signal", coin="YOKCOIN").status_code == 400
    assert gonder(bot3, "super_long_signal", exchange="okx").status_code == 400  # .env'de OKX anahtarı yok
    assert gonder(bot3, "super_long_signal", exchange="kapali").status_code == 400  # kaldıraç yok
    assert any("vadeli işlem yok" in m for m in SahteTelebot.mesajlar)
    assert excel() == "0"


def test_sol_long_ac_yarim_tam_kapa(bot3):
    gonder(bot3, "super_long_signal")
    b = bot3.borsa("binance")
    assert excel() == "binance|SOL|LONG"
    assert b.pozisyonlar["SOL/USDT:USDT"] == 6.33  # 100 * 0.95 * 10 / 150
    assert b.kaldirac["SOL/USDT:USDT"] == 10
    gonder(bot3, "super_long_close", half=1)
    assert b.pozisyonlar["SOL/USDT:USDT"] == 3.17 and excel() == "binance|SOL|LONG"
    gonder(bot3, "super_long_close")
    assert b.pozisyonlar["SOL/USDT:USDT"] == 0 and excel() == "0"


def test_kontrat_buyuklugu_ve_kaldirac(bot3):
    gonder(bot3, "super_short_signal", coin="PEPEUSDT.P", exchange="bybit", leverage=3)
    b = bot3.borsa("bybit")
    # 100 * 0.95 * 3 / 0.00001 = 28.5 milyon PEPE = 28500 kontrat (1 kontrat = 1000 PEPE)
    assert b.pozisyonlar["PEPE/USDT:USDT"] == -28500 and b.kaldirac["PEPE/USDT:USDT"] == 3
    assert excel() == "bybit|PEPE|SHORT"


def test_eski_event_yazimi(bot3):
    gonder(bot3, "super_long_signal-BTC", coin="BTC")
    assert excel() == "binance|BTC|LONG" and bot3.borsa("binance").pozisyonlar["BTC/USDT:USDT"] == 0.009


def test_switch_farkli_borsa(bot3):
    gonder(bot3, "super_long_signal")
    gonder(bot3, "super_short_signal", coin="DOGE", exchange="bybit")
    assert bot3.borsa("binance").pozisyonlar["SOL/USDT:USDT"] == 0
    assert bot3.borsa("bybit").pozisyonlar["DOGE/USDT:USDT"] == -4750
    assert excel() == "bybit|DOGE|SHORT"
    assert excel(1, 0) == "++SOL LONG++" and excel(2, 0) == "--SOL LONG--" and excel(3, 0) == "++DOGE SHORT++"


def test_ayni_yon_veya_ayni_coin_reddedilir(bot3):
    gonder(bot3, "super_long_signal")
    gonder(bot3, "super_long_signal", coin="DOGE")
    gonder(bot3, "super_short_signal")
    gonder(bot3, "super_short_close", coin="DOGE")
    assert excel() == "binance|SOL|LONG" and len(bot3.borsa("binance").emirler) == 1


def test_borsa_reddederse(bot3):
    bot3.borsa("binance").hata = True
    gonder(bot3, "super_long_signal")
    assert excel() == "0" and any("açılamadı" in m for m in SahteTelebot.mesajlar)


def test_yeniden_baslatinca_kar_hesabi(bot3):
    gonder(bot3, "super_long_signal")
    bot3.borsalar.clear()  # bot yeniden başladı
    yeni = bot3.borsa("binance")
    yeni.piyasa = {**yeni.piyasa, "SOL": (165, 1, 0.01)}
    yeni.pozisyonlar["SOL/USDT:USDT"] = 6.33
    gonder(bot3, "super_long_close")
    assert excel(2, 4) == "+10.0%" and excel() == "0"


def test_testnet(bot3, monkeypatch):
    monkeypatch.setenv("BINANCE_TESTNET", "1")
    assert bot3.borsa("binance").sandbox is True


def test_telegram_stop_cont_durum(bot3, tg3):
    gonder(bot3, "super_long_signal")
    asyncio.run(tg3.stop_command(None, None))
    asyncio.run(tg3.stop_command(None, None))
    gonder(bot3, "super_short_signal", coin="DOGE")
    assert excel() == "5" and "DOGE/USDT:USDT" not in bot3.borsa("binance").pozisyonlar
    asyncio.run(tg3.continue_command(None, None))
    assert excel() == "binance|SOL|LONG"
    asyncio.run(tg3.durum(None, None))
    assert "binance SOL LONG" in tg3.mesajlar[-1] and "150" in tg3.mesajlar[-1]


def test_telegram_close_ve_set(bot3, tg3):
    gonder(bot3, "super_short_signal", coin="DOGE", exchange="bybit")
    asyncio.run(tg3.close_all_command(None, types.SimpleNamespace(args=[])))
    assert bot3.borsa("bybit").pozisyonlar["DOGE/USDT:USDT"] == 0 and excel() == "0"
    cevaplar = []

    async def cevap(text):
        cevaplar.append(text)
    update = types.SimpleNamespace(message=types.SimpleNamespace(reply_text=cevap))
    asyncio.run(tg3.set_value(update, types.SimpleNamespace(args=["bybit", "sol", "long", "140"])))
    assert excel() == "bybit|SOL|LONG" and float(excel(0, 8)) == 140
    asyncio.run(tg3.set_value(update, types.SimpleNamespace(args=["bybit", "SOL", "yukari"])))
    assert "Kullanım" in cevaplar[-1] and excel() == "bybit|SOL|LONG"
    asyncio.run(tg3.set_value(update, types.SimpleNamespace(args=["0"])))
    assert excel() == "0"


def test_pine_mesaji(bot3):
    # tradingview/ess_sinyal.pine'in ürettiği mesajla aynı biçim
    mesaj = ('{"event": "super_long_signal-SOL", "coin": "SOL", "exchange": "bybit", "leverage": 5, "half": 0, '
             '"price": 150.2, "Macd": 1.2, "Macd1": NaN, "Macd2": NaN, "Rsi": 55, "Rsi1": 50, "Rsi2": 49, '
             '"volume": 10, "volume1": 9, "volume2": 8}')
    assert bot3.test.post("/webhook?key=test_key", data=mesaj, content_type="application/json").status_code == 200
    assert excel() == "bybit|SOL|LONG" and bot3.borsa("bybit").kaldirac["SOL/USDT:USDT"] == 5
