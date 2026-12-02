import importlib
import shutil
import sys
import types
from pathlib import Path

import pytest

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK))


class SahteBinance:
    def __init__(self, *args, **kwargs):
        self.fiyat = {"BTCUSDT": "100000", "ETHUSDT": "3000"}
        self.pozisyonlar = {"BTCUSDT": 0.0, "ETHUSDT": 0.0}
        self.emirler = []
        self.hata = False

    def futures_account_balance(self):
        return [{"asset": "USDT", "balance": "100", "availableBalance": "100"}]

    def futures_account(self):
        return {}

    def futures_change_leverage(self, **kw):
        pass

    def futures_exchange_info(self):
        return {"symbols": [{"symbol": s, "filters": [{"filterType": "LOT_SIZE", "minQty": "0.001", "stepSize": "0.001"}]}
                            for s in self.fiyat]}

    def get_symbol_ticker(self, symbol):
        return {"price": self.fiyat[symbol]}

    def futures_position_information(self, symbol):
        return [{"positionAmt": str(self.pozisyonlar[symbol])}]

    def futures_create_order(self, **kw):
        from binance.exceptions import BinanceAPIException
        if self.hata:
            raise BinanceAPIException(types.SimpleNamespace(status_code=400, text='{"code":-2019,"msg":"Margin is insufficient."}'), 400, '{"code":-2019,"msg":"Margin is insufficient."}')
        miktar = float(kw["quantity"])
        if round(miktar, 3) != miktar:
            raise BinanceAPIException(types.SimpleNamespace(status_code=400, text='{"code":-1111,"msg":"Precision is over the maximum defined for this asset."}'), 400, '{"code":-1111,"msg":"Precision is over the maximum defined for this asset."}')
        yon = 1 if kw["side"] == "BUY" else -1
        mevcut = self.pozisyonlar[kw["symbol"]]
        if kw.get("reduceOnly"):
            miktar = min(miktar, abs(mevcut))
        self.pozisyonlar[kw["symbol"]] = round(mevcut + yon * miktar, 6)
        self.emirler.append(kw)
        return {"orderId": len(self.emirler), **kw}

    def futures_cancel_all_open_orders(self, symbol):
        pass

    def get_open_orders(self, symbol=None):
        return []


class SahteTelebot:
    mesajlar = []

    def __init__(self, token):
        pass

    def send_message(self, chat_id, text):
        SahteTelebot.mesajlar.append(text)


@pytest.fixture
def bot(tmp_path, monkeypatch):
    import binance.client
    import telebot
    shutil.copy(KOK / "ornek_pozisyonlar_kayit.xlsx", tmp_path / "pozisyonlar_kayit.xlsx")
    monkeypatch.chdir(tmp_path)
    for ad, deger in {"BINANCE_API_KEY": "x", "BINANCE_API_SECRET": "x", "TELEGRAM_TOKEN": "1:x",
                      "TELEGRAM_CHAT_ID": "-100", "WEBHOOK_KEY": "test_key"}.items():
        monkeypatch.setenv(ad, deger)
    monkeypatch.setattr(binance.client, "Client", SahteBinance)
    monkeypatch.setattr(telebot, "TeleBot", SahteTelebot)
    SahteTelebot.mesajlar = []
    sys.modules.pop("ESS_TRADING_2_7", None)
    spec = importlib.util.spec_from_file_location("ESS_TRADING_2_7", KOK / "ESS_TRADING_2.7.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    modul.test = modul.app.test_client()
    return modul


@pytest.fixture
def tg(bot, monkeypatch):
    sys.modules.pop("Telegram_ess_bot", None)
    spec = importlib.util.spec_from_file_location("Telegram_ess_bot", KOK / "Telegram_ess_bot.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    modul.client = bot.client
    modul.mesajlar = []

    async def kaydet(text):
        modul.mesajlar.append(text)
    monkeypatch.setattr(modul, "send_telegram_message", kaydet)
    return modul
