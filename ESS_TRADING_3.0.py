from flask import Flask, request, jsonify, abort
from urllib.parse import urlparse, parse_qs
import ccxt
import pandas as pd
from datetime import datetime
import openpyxl
from openpyxl.styles import Font
import telebot
from threading import Lock
import logging
import os
import shutil
from dotenv import load_dotenv

load_dotenv()

"""3.0 ile BTC/ETH ve sadece Binance yerine istenen coin ve borsa ile işlem yapılabiliyor (ccxt)."""
# Webhook'ta "coin" ve "exchange" zorunlu. Eski sürüm eski/ klasöründe.

# ilk çalıştırmada eksik ayar varsa anlaşılır şekilde söyle
if not os.getenv("WEBHOOK_KEY"):
    print(".env dosyasında eksik ayar var: WEBHOOK_KEY\nREADME'deki Setup kısmına bak.")
    exit()
if not os.path.exists("pozisyonlar_kayit.xlsx"):  # ilk çalıştırmada boş şablondan oluştur
    shutil.copy("ornek_pozisyonlar_kayit.xlsx", "pozisyonlar_kayit.xlsx")

# Sadece bu IP'lerden gelen HTTP logları gösterilecek
ALLOWED_IPS = os.getenv("ALLOWED_IPS", "127.0.0.1").split(",")

class IPFilter(logging.Filter):
    def filter(self, record):
        return any(ip in record.getMessage() for ip in ALLOWED_IPS)

# Werkzeug loglarını al ve filtreyi uygula
werkzeug_log = logging.getLogger('werkzeug')
werkzeug_log.addFilter(IPFilter())

# Aynı anda 2 işlemin girmesini engellemeye sağlayan fonksiyon
lock = Lock()

"""Telegram API ve chat ID"""
TOKEN = os.getenv("TELEGRAM_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

levarage = int(os.getenv("LEVERAGE", "10"))
borsalar = {}  # her borsaya bir kere bağlanılıyor

# dosyaya kayıt
dosya_excel = openpyxl.load_workbook("pozisyonlar_kayit.xlsx")
sayfsa_excel = dosya_excel.active


def Kayit(Symbol, MACD, RSI, Volume, position, kazanc):
    df = pd.read_excel("pozisyonlar_kayit.xlsx", header=None)
    value = df.iloc[0, 6]  # 1. satır = index 0, 7. sütun = index 6
    zaman = datetime.now().strftime("%d-%m-%Y %H:%M:%S")
    print("Okunan Değer:", value)
    sayfsa_excel.cell(row=int(value), column=1, value=Symbol)
    sayfsa_excel.cell(row=int(value), column=2, value=f"{'| '.join(map(str, MACD))}")
    sayfsa_excel.cell(row=int(value), column=3, value=f"{'| '.join(map(str, RSI))}")
    sayfsa_excel.cell(row=int(value), column=4, value=f"{'| '.join(map(str, Volume))}")
    sayfsa_excel.cell(row=int(value), column=6, value=zaman)
    if (position == "LONG" or position == "SHORT"):
        konum = "A" + str(int(value))
        sayfsa_excel[konum].font = Font(color="FF0000")
        sayfsa_excel.cell(row=int(value), column=5, value=str(round(float(kazanc),2)) + "%")
        konumkazanc = "E" + str(int(value))
        if float(kazanc) >= 0:
            sayfsa_excel[konumkazanc].font = Font(color="00FF00")
            sayfsa_excel.cell(row=int(value), column=5, value="+" + str(round(float(kazanc),2)) + "%")
        elif float(kazanc) < 0:
            sayfsa_excel[konumkazanc].font = Font(color="FF0000")
    else:
        konum = "A" + str(int(value))
        sayfsa_excel[konum].font = Font(color="00FF00")
        sayfsa_excel.cell(row=int(value), column=5, value="↓↓↓↓↓")

    sayfsa_excel.cell(row=1, column=7, value=str(int(value) + 1))
    dosya_excel.save('pozisyonlar_kayit.xlsx')


# Telegram mesaj gönderme
def send_telegram_message(text):
    try:
        bot = telebot.TeleBot(TOKEN)
        bot.send_message(chat_id=CHAT_ID, text=text)
    except Exception as e:
        print(f"Telegram mesajı gönderilemedi: {e}")


# borsa adı ccxt'deki gibi yazılır: binance, bybit, okx, bitget...
def borsa_baglan(ad):
    if ad in borsalar:
        return borsalar[ad]
    if ad not in ccxt.exchanges:
        print(f"{ad} diye bir borsa yok! (binance, bybit, okx, bitget gibi yazılmalı)")
        return None
    AD = ad.upper()
    if not os.getenv(f"{AD}_API_KEY") or not os.getenv(f"{AD}_API_SECRET"):
        print(f".env dosyasında {AD}_API_KEY ve {AD}_API_SECRET yok!")
        return None
    ayar = {'apiKey': os.getenv(f"{AD}_API_KEY"), 'secret': os.getenv(f"{AD}_API_SECRET"), 'options': {'defaultType': 'swap'}}
    if os.getenv(f"{AD}_API_PASSWORD"):  # okx, bitget, kucoin passphrase istiyor
        ayar['password'] = os.getenv(f"{AD}_API_PASSWORD")
    borsa = getattr(ccxt, ad)(ayar)
    if os.getenv(f"{AD}_TESTNET") == "1":
        borsa.set_sandbox_mode(True)
    borsa.load_markets()
    borsalar[ad] = borsa
    return borsa


# USDT'li sürekli vadeli (perpetual) işlem var mı
def sembol_bul(borsa, coin):
    symbol = f"{coin}/USDT:USDT"
    if symbol in borsa.markets and borsa.markets[symbol].get('swap'):
        return symbol
    return None


def bakiye(borsa):
    usdt = borsa.fetch_balance().get('USDT', {})
    return float(usdt.get('total') or 0), float(usdt.get('free') or 0)


def fiyat(borsa, symbol):
    return float(borsa.fetch_ticker(symbol)['last'])


def open_position(borsa, symbol, position, kaldirac):
    try:
        toplam, USDT_miktar = bakiye(borsa)
        print(f"Futures hesabınızdaki USDT bakiyesi: {toplam}")
        try:
            borsa.set_leverage(kaldirac, symbol)
        except Exception as e:
            print(f"Kaldıraç ayarlanamadı (zaten {kaldirac}x olabilir): {e}")
        # Borsalarda miktar kontrat sayısı ile verilir, kontrat büyüklüğü borsaya göre değişir
        kontrat = borsa.market(symbol).get('contractSize') or 1
        Coin_fiyat = fiyat(borsa, symbol)
        Quantity = float(borsa.amount_to_precision(symbol, (USDT_miktar * 0.95 * kaldirac) / Coin_fiyat / kontrat))
        print(Quantity)
        order = borsa.create_order(symbol, 'market', 'buy' if position == "LONG" else 'sell', Quantity)
        print(f"{position} pozisyon açıldı: {order}")
        return order
    except Exception as e:
        print(f"API Hatası: {e}")


def pozisyon_miktari(borsa, symbol):
    for position in borsa.fetch_positions([symbol]):
        if position['symbol'] == symbol and float(position.get('contracts') or 0) != 0:
            return abs(float(position['contracts']))
    return 0


def close_half(borsa, symbol, counter, quantity):
    print("close half fonksiyonu tetiklendi. Pozisyonun yarısı kapatılacak.")
    try:
        close_order = borsa.create_order(symbol, 'market', 'sell' if counter == "LONG" else 'buy',
                                         float(borsa.amount_to_precision(symbol, quantity * 0.5)),
                                         params={'reduceOnly': True})  # Acik pozisyon varsa kapar yoksa islem yapmaz
        print(f"{counter} pozisyonunun yarısı kapatıldı: {close_order}")
        return close_order
    except Exception as e:
        print(f"API Hatası: {e}")


def close_position(borsa, symbol, counter, half):
    try:
        kapatilacak = pozisyon_miktari(borsa, symbol)
        if kapatilacak == 0:
            print("Borsada açık pozisyon bulunamadı.")
            return None
        if half == 1:
            return close_half(borsa, symbol, counter, kapatilacak)
        close_order = borsa.create_order(symbol, 'market', 'sell' if counter == "LONG" else 'buy', kapatilacak,
                                         params={'reduceOnly': True})
        print(f"{counter} pozisyonu kapatıldı: {close_order}")
        return close_order
    except Exception as e:
        print(f"API Hatası: {e}")


# Kapama, telegram mesajı ve excel kaydı (switch ve close sinyali ikisi de kullanıyor)
def pozisyon_kapat(borsa_adi, coin, yon, HALF, giris_fiyat, para, macd_list, rsi_list, volume_list):
    borsa = borsa_baglan(borsa_adi)
    symbol = sembol_bul(borsa, coin)
    close_position(borsa, symbol, yon, HALF)
    PRICE = fiyat(borsa, symbol)
    if giris_fiyat:
        Kazanc_yuzde = ((PRICE - giris_fiyat) / giris_fiyat) * (100 if yon == "LONG" else -100)
    else:
        Kazanc_yuzde = 0
    Close_msg = (f"{coin} {yon} KAPAMA pozisyonu tetiklenmiştir!\nBorsa: {borsa_adi}\n"
                 f"Durum: {'Yarım kapama' if HALF == 1 else 'Tam kapama'}\nÇıkılan fiyat:{PRICE}\n"
                 f"------------------------------------\nTahmini kazanç/kayıp: {str(round(Kazanc_yuzde, 2))}%\n"
                 f"({giris_fiyat}-{PRICE})\n------------------------------------\n"
                 f"Çıkış tipi: MARKET({yon})\nHesaptaki güncel para:{para}")
    send_telegram_message(Close_msg)
    try:
        Kayit(f"--{coin} {yon}--", macd_list, rsi_list, volume_list, yon, Kazanc_yuzde)
    except:
        print("Kayıt yapılamadı.")


"""Server ile emir verme ve kontrol makenizması"""
# server islemleri
app = Flask(__name__)
SC_KEY = os.getenv("WEBHOOK_KEY")

@app.route('/webhook', methods=['POST'])
def webhook():
    query = parse_qs(urlparse(request.url).query)
    key = query.get("key", [None])[0]
    if key != SC_KEY:
        print(f"Yetkisiz istek geldi. IP: {request.remote_addr}")
        abort(403)
    with lock:
        global dosya_excel, sayfsa_excel
        dosya_excel = openpyxl.load_workbook("pozisyonlar_kayit.xlsx")
        sayfsa_excel = dosya_excel.active

        # H1: "0" = pozisyon yok, "5" = bot durduruldu, "binance|SOL|LONG" = açık pozisyon. I1: giriş fiyatı
        pozisyon = str(sayfsa_excel.cell(row=1, column=8).value or "0")
        try:
            giris_fiyat = float(sayfsa_excel.cell(row=1, column=9).value)
        except:
            giris_fiyat = None
        # Webhook'tan gelen JSON verisini alıyoruz
        data = request.get_json(silent=True)
        print(f"Webhook'tan gelen veri: {data}")

        if not data or 'event' not in data:
            print("Veri içinde 'event' bulunamadı.")
            return jsonify({"message": "Webhook alındı"}), 200

        # 3.0: coin ve borsa adı zorunlu
        coin = str(data.get('coin', '')).upper().replace(".P", "")
        if coin.endswith("USDT") and coin != "USDT":  # SOLUSDT yazılırsa SOL al
            coin = coin[:-4]
        borsa_adi = str(data.get('exchange', '')).lower()
        if not coin or not borsa_adi:
            print("Webhook'ta 'coin' ve 'exchange' zorunlu!")
            return jsonify({"message": "coin ve exchange zorunlu"}), 400
        try:
            HALF = int(data['half'])
        except:
            print("Gerçek sinyal değil!(Test amaçlı olabilir)")
            abort(403)
        event = data['event'].split('-')[0]  # eski "super_long_signal-BTC" yazımı da çalışsın
        kaldirac = int(data.get('leverage', levarage))

        try:
            borsa = borsa_baglan(borsa_adi)
        except Exception as e:
            print(f"{borsa_adi} bağlantı hatası: {e}")
            borsa = None
        if borsa is None:
            send_telegram_message(f"{borsa_adi} borsasına bağlanılamadı! Logu kontrol et.")
            return jsonify({"message": "Borsaya bağlanılamadı"}), 400
        symbol = sembol_bul(borsa, coin)
        if symbol is None:
            print(f"{borsa_adi} borsasında {coin}/USDT vadeli işlem yok.")
            send_telegram_message(f"{borsa_adi} borsasında {coin}/USDT vadeli işlem yok!")
            return jsonify({"message": "Coin bulunamadı"}), 400
        if not borsa.has.get('setLeverage'):
            print(f"{borsa_adi} kaldıraç ayarını desteklemiyor.")
            return jsonify({"message": "Kaldıraç desteklenmiyor"}), 400

        try:
            para = bakiye(borsa)[0]
            print(f"Futures hesabınızdaki USDT bakiyesi: {para}")
        except Exception as e:
            print(f"Bakiye alınamadı: {e}")
            para = "?"

        try:
            macd = str(round(float(data.get('Macd', 0)), 2))
            macd1 = str(round(float(data.get('Macd1', 0)), 2))
            macd2 = str(round(float(data.get('Macd2', 0)), 2))
            macd_list = (macd2, macd1, macd)
            rsi = str(round(float(data.get('Rsi', 0)), 2))
            rsi1 = str(round(float(data.get('Rsi1', 0)), 2))
            rsi2 = str(round(float(data.get('Rsi2', 0)), 2))
            rsi_list = (rsi2, rsi1, rsi)
            volume = str(round(float(data.get('volume', 0)), 2))
            volume1 = str(round(float(data.get('volume1', 0)), 2))
            volume2 = str(round(float(data.get('volume2', 0)), 2))
            volume_list = (volume2, volume1, volume)
        except:
            macd_list = rsi_list = volume_list = ("0", "0", "0")

        yon = "LONG" if "long" in event else "SHORT"
        yeni = f"{borsa_adi}|{coin}|{yon}"

# ((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((
# ))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))

        # LONG/SHORT açma
        if event == 'super_long_signal' or event == 'super_short_signal':
            print(f"{coin} {yon} sinyali tetiklendi. ({borsa_adi})")
            if pozisyon == "5":
                print("Bot Telegram'dan durduruldu, sinyal alınmadı.")
            elif pozisyon != "0" and "|" not in pozisyon:
                print("Excel'deki pozisyon eski sürümden kalma. Telegram'dan /set 0 yaz.")
            elif pozisyon != "0":
                eski_borsa, eski_coin, eski_yon = pozisyon.split("|")
                # farklı coinde ters yönde pozisyon varsa switch
                if eski_yon != yon and (eski_borsa, eski_coin) != (borsa_adi, coin):
                    print(f"{eski_coin} {eski_yon}->{coin} {yon} switch atıldı.")
                    pozisyon_kapat(eski_borsa, eski_coin, eski_yon, 0, giris_fiyat, para,
                                   ["0","0","0"], ["0","0","0"], ["0","0","0"])
                    sayfsa_excel.cell(row=1, column=8, value="0") # pozisyon = 0
                    pozisyon = "0"
                else:
                    print("Halihazırda açık olan bir pozisyon vardır!")
                    print("Mevcut pozisyon: ", pozisyon)

            if pozisyon == "0":
                if open_position(borsa, symbol, yon, kaldirac) is None:
                    send_telegram_message(f"{coin} {yon} pozisyonu açılamadı! ({borsa_adi}) Borsa hatası için logu kontrol et.")
                    dosya_excel.save('pozisyonlar_kayit.xlsx')
                    return jsonify({"message": "Pozisyon açılamadı"}), 200
                PRICE = fiyat(borsa, symbol)
                Open_msg = f"""{coin} {yon} AÇMA pozisyonu tetiklenmiştir!\nBorsa: {borsa_adi}\nAçılan fiyat: {PRICE}\nKaldıraç: {kaldirac}x\nAlım tipi: MARKET({yon})"""
                send_telegram_message(Open_msg)
                try:
                    Kayit(f"++{coin} {yon}++", macd_list, rsi_list, volume_list, "---", 0)
                except:
                    print("Kayıt yapılamadı.")
                print("Önce pozisyon: ", pozisyon)
                sayfsa_excel.cell(row=1, column=8, value=yeni) # pozisyon = borsa|coin|yön
                sayfsa_excel.cell(row=1, column=9, value=PRICE) # giriş fiyatı
                dosya_excel.save('pozisyonlar_kayit.xlsx')
                print("Sonra pozisyon: ", yeni)

# \\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\OPEN\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\
# /////////////////////////////////////////////////CLOSE////////////////////////////////////////////////////////////////

        # LONG/SHORT kapama
        elif event == 'super_long_close' or event == 'super_short_close':
            print(f"{coin} {yon} close sinyali tetiklendi. ({borsa_adi})")
            if pozisyon != yeni:
                print("Halihazırda öyle bir pozisyon yoktur!")
                print("Mevcut pozisyon: ", pozisyon)
            else:
                pozisyon_kapat(borsa_adi, coin, yon, HALF, giris_fiyat, para, macd_list, rsi_list, volume_list)
                if HALF == 0:
                    print("Önce pozisyon: ", pozisyon)
                    sayfsa_excel.cell(row=1, column=8, value="0") # pozisyon = 0
                    dosya_excel.save('pozisyonlar_kayit.xlsx')
                    print("Sonra pozisyon: 0")

# ((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((
# ))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))

        else:
            print("Başka bir event türü.")

        # API başarılı yanıt döndürüyoruz
        return jsonify({"message": "Webhook alındı"}), 200


"""Sunucu"""
# Flask sunucusunu çalıştırma
if __name__ == '__main__':
    app.run(debug=False, host='0.0.0.0', port=8080)  # Sunucu 8080 portunda çalışacak
