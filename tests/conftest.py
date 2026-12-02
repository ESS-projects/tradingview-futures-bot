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
    spec = importlib.util.spec_from_file_location("ESS_TRADING_2_7", KOK / "eski" / "ESS_TRADING_2.7.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    modul.test = modul.app.test_client()
    return modul


@pytest.fixture
def tg(bot, monkeypatch):
    sys.modules.pop("Telegram_ess_bot", None)
    spec = importlib.util.spec_from_file_location("Telegram_ess_bot", KOK / "eski" / "Telegram_ess_bot.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    modul.client = bot.client
    modul.mesajlar = []

    async def kaydet(text):
        modul.mesajlar.append(text)
    monkeypatch.setattr(modul, "send_telegram_message", kaydet)
    return modul


# ---------------- 3.0 (ccxt) ----------------

class SahteBorsa:
    # ccxt borsası gibi davranır. Kontrat büyüklüğü ve adım borsaya göre değişir
    piyasa = {"BTC": (100000, 1, 0.001), "SOL": (150, 1, 0.01), "DOGE": (0.2, 1, 1)}
    has = {"setLeverage": True, "cancelAllOrders": True}
    tum = {}

    def __init__(self, ayar):
        self.ayar = ayar
        self.pozisyonlar = {}
        self.emirler = []
        self.kaldirac = {}
        self.hata = False
        self.markets = {f"{c}/USDT:USDT": {"swap": True, "contractSize": k, "adim": a} for c, (_, k, a) in self.piyasa.items()}
        SahteBorsa.tum[type(self).__name__] = self

    def load_markets(self):
        return self.markets

    def set_sandbox_mode(self, acik):
        self.sandbox = acik

    def market(self, symbol):
        return self.markets[symbol]

    def set_leverage(self, kaldirac, symbol):
        self.kaldirac[symbol] = kaldirac

    def fetch_balance(self):
        return {"USDT": {"total": 100.0, "free": 100.0}}

    def fetch_ticker(self, symbol):
        return {"last": self.piyasa[symbol.split("/")[0]][0]}

    def amount_to_precision(self, symbol, miktar):
        adim = self.markets[symbol]["adim"]
        sonuc = int(round(miktar / adim, 9)) * adim
        if sonuc <= 0:
            raise ValueError("amount must be greater than minimum amount precision")
        return f"{sonuc:.8f}".rstrip("0").rstrip(".")

    def create_order(self, symbol, tip, yon, miktar, price=None, params=None):
        if self.hata:
            raise Exception("binance {\"code\":-2019,\"msg\":\"Margin is insufficient.\"}")
        mevcut = self.pozisyonlar.get(symbol, 0)
        if (params or {}).get("reduceOnly"):
            miktar = min(miktar, abs(mevcut))
        self.pozisyonlar[symbol] = round(mevcut + (miktar if yon == "buy" else -miktar), 8)
        self.emirler.append((symbol, yon, miktar, params))
        return {"id": len(self.emirler)}

    def fetch_positions(self, semboller):
        return [{"symbol": s, "contracts": abs(m), "side": "long" if m > 0 else "short"}
                for s, m in self.pozisyonlar.items() if s in semboller and m != 0]

    def cancel_all_orders(self, symbol):
        pass


class binance(SahteBorsa):
    pass


class bybit(SahteBorsa):
    piyasa = {"SOL": (150, 1, 0.1), "DOGE": (0.2, 1, 1), "PEPE": (0.00001, 1000, 1)}


class kapali(SahteBorsa):
    has = {"setLeverage": False}


def modul_yukle(ad, dosya):
    sys.modules.pop(ad, None)
    spec = importlib.util.spec_from_file_location(ad, KOK / dosya)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


@pytest.fixture
def bot3(tmp_path, monkeypatch):
    import ccxt
    import telebot
    shutil.copy(KOK / "ornek_pozisyonlar_kayit.xlsx", tmp_path / "pozisyonlar_kayit.xlsx")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: None)
    for ad, deger in {"BINANCE_API_KEY": "x", "BINANCE_API_SECRET": "x", "BYBIT_API_KEY": "x", "BYBIT_API_SECRET": "x",
                      "KAPALI_API_KEY": "x", "KAPALI_API_SECRET": "x", "TELEGRAM_TOKEN": "1:x",
                      "TELEGRAM_CHAT_ID": "-100", "WEBHOOK_KEY": "test_key"}.items():
        monkeypatch.setenv(ad, deger)
    monkeypatch.delenv("OKX_API_KEY", raising=False)
    for sinif in (binance, bybit, kapali):
        monkeypatch.setattr(ccxt, sinif.__name__, sinif, raising=False)
    monkeypatch.setattr(ccxt, "exchanges", ccxt.exchanges + ["kapali"])
    monkeypatch.setattr(telebot, "TeleBot", SahteTelebot)
    SahteTelebot.mesajlar = []
    SahteBorsa.tum = {}
    modul = modul_yukle("ESS_TRADING_3_0", "ESS_TRADING_3.0.py")
    modul.test = modul.app.test_client()
    modul.borsa = lambda ad: modul.borsa_baglan(ad)
    return modul


@pytest.fixture
def tg3(bot3, monkeypatch):
    modul = modul_yukle("Telegram_ess_bot_3_0", "Telegram_ess_bot_3.0.py")
    modul.borsalar = bot3.borsalar  # iki bot aynı (sahte) borsayı görsün
    modul.mesajlar = []

    async def kaydet(text):
        modul.mesajlar.append(text)
    monkeypatch.setattr(modul, "send_telegram_message", kaydet)
    return modul
