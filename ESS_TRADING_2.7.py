from flask import Flask, request, jsonify, abort
from urllib.parse import urlparse, parse_qs
from binance.client import Client
from binance.exceptions import BinanceAPIException
import pandas as pd
import time
from datetime import datetime
import openpyxl
from openpyxl.styles import Font
import telebot
from threading import Lock
import math
import logging
import os
import shutil
from dotenv import load_dotenv

load_dotenv()

# ilk çalıştırmada eksik ayar varsa anlaşılır şekilde söyle
eksik = [ad for ad in ["BINANCE_API_KEY", "BINANCE_API_SECRET", "WEBHOOK_KEY"] if not os.getenv(ad)]
if eksik:
    print(f".env dosyasında eksik ayar var: {', '.join(eksik)}\nREADME'deki Setup kısmına bak.")
    exit()
if not os.path.exists("pozisyonlar_kayit.xlsx"):  # ilk çalıştırmada boş şablondan oluştur
    shutil.copy("ornek_pozisyonlar_kayit.xlsx", "pozisyonlar_kayit.xlsx")

# Sadece bu IP'lerden gelen HTTP logları gösterilecek
#ALLOWED_IPS = ['127.0.0.1', '1.2.3.4']
ALLOWED_IPS = os.getenv("ALLOWED_IPS", "127.0.0.1").split(",")

class IPFilter(logging.Filter):
    def filter(self, record):
        return any(ip in record.getMessage() for ip in ALLOWED_IPS)

# Werkzeug loglarını al ve filtreyi uygula
werkzeug_log = logging.getLogger('werkzeug')
werkzeug_log.addFilter(IPFilter())

# 2.6 da endpointler için koruma eklendi(secretkey ve çektra koruma)
# Ayrica IP filtresi eklendi. Gereksiz IP ler loglanmiyacak

# Aynı anda 2 işlemin girmesini engellemeye sağlayan fonksiyon
lock = Lock()

"""1.3 ile birlikte Excel ile veri tutma başlamıştır!"""

"""2.4 ile piyasada switch fonksiyonu geldi."""

""" Binance hesabına ulaşım"""
# API keyleri
api_key = os.getenv("BINANCE_API_KEY")
api_gizli = os.getenv("BINANCE_API_SECRET")
# hesaba giris
client = Client(api_key, api_gizli, testnet=os.getenv("BINANCE_TESTNET") == "1")

"""Telegram API ve chat ID"""
TOKEN = os.getenv("TELEGRAM_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

""" Long açıp kapama"""
# futures hesabina giris
musteri = client.futures_account
symbolBTC = 'BTCUSDT'
symbolETH = 'ETHUSDT'
levarage = 5
cikis_para = 0
# Future'deki USDT miktari hesaplama
futures_balance = client.futures_account_balance()

# dosyaya kayıt
dosya_excel = openpyxl.load_workbook("pozisyonlar_kayit.xlsx")
sayfsa_excel = dosya_excel.active


def Kayit(Symbol, MACD, RSI, Volume, position, kazanc):
    #Kayit("--BTC SHORT--", macd_list, rsi_list, volume_list, "SHORT", Kazanc_yuzde)
    # Excel dosyasını oku
    # Header'ı None yaparak indeksleri koruyoruz
    # sayfa["A1"].font = Font(color="FF0000")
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


# long pozisyonu açıp-kapama.
def open_position(symbol, position):
    try:
        futures_balance = client.futures_account_balance()
        for asset in futures_balance:
            if asset['asset'] == 'USDT':  # USDT bakiyesi
                print(f"Futures hesabınızdaki USDT bakiyesi: {asset['balance']}")
                USDT_miktar = asset['balance']
        # hassasiyet = 3 if symbol == "BTCUSDT" else 2 şimdilik gerek yok
        client.futures_change_leverage(symbol=symbol, leverage=10)
        # Pozisyonlardaki miktarı alır ve hesapta kullanılabilir doları hesaplar
        """positions = client.futures_account()["positions"]
        open_positions = [pos for pos in positions if float(pos["positionAmt"]) != 0]
        for pos in open_positions:
            USDT_miktar -= (float(pos['positionAmt']) * float(pos['entryPrice']))
        print(f"Hesabınızdaki kullanılabilir USDT bakiyesi: {USDT_miktar}")"""
        exchange_info = client.futures_exchange_info()  # Bu max alınabilecek ondalığı hesaplar
        for s in exchange_info['symbols']:
            if s['symbol'] == symbol:
                for f in s['filters']:
                    if f['filterType'] == 'LOT_SIZE':
                        min_qty = float(f['minQty'])
                        step_size = float(f['stepSize'])
                        precision = abs(int(round(-1 * math.log10(step_size))))

        # Coin fiyatını alır ve pozisyona girilicek miktarı hesaplar
        Coin_fiyat = client.get_symbol_ticker(symbol=symbol)['price']
        Quantity = math.floor(((float(USDT_miktar) * 0.95 * 10) / float(Coin_fiyat)) * (10 ** precision)) / (
                10 ** precision)
        print(Quantity)
        order = client.futures_create_order(
            symbol=symbol,
            side='BUY' if position == "LONG" else 'SELL',  # Alım işlemi (long pozisyon)
            type='MARKET',  # Piyasadan anlık fiyatla işlem yapıyoruz
            quantity=Quantity  # Miktar
        )
        print(f"{position} pozisyon açıldı: {order}")
        for asset in futures_balance:
            if asset['asset'] == 'USDT':  # USDT bakiyesi
                print(f"kullanılabilir USDT Bakiyesi: {asset['availableBalance']}")
        return order
    except BinanceAPIException as e:
        print(f"API Hatası: {e.message}")


def close_half(symbol, counter, para, quantity):
    print("close half fonksiyonu tetiklendi. Pozisyonun yarısı kapatılacak.")
    try:
        close_order = client.futures_create_order(
            symbol=symbol,
            side='SELL' if counter == "LONG" else 'BUY',  # Satış işlemi (Long pozisyonu kapatmak için)
            type='MARKET',  # Piyasadan anlık fiyatla işlem yapıyoruz
            quantity=math.floor(quantity * 0.5 * 1000) / 1000,  # Pozisyon miktarının yarısı
            reduceOnly=True  # Acik long varsa kapar yoksa islem yapmaz
        )
        print(f"{counter} pozisyonu kapatıldı: {close_order}")
        return close_order
    except BinanceAPIException as e:
        print(f"API Hatası: {e.message}")


def close_position(symbol, counter, para, half):
    try:
        futures_balance = client.futures_account_balance()
        for asset in futures_balance:
            if asset['asset'] == 'USDT':  # USDT bakiyesi
                print(f"Futures hesabınızdaki USDT bakiyesi: {asset['balance']}")
                para = float(asset['balance'])
        positions = client.futures_position_information(symbol=symbol)
        for position in positions:
            if float(position['positionAmt']) != 0:  # Pozisyon varsa
                kapatilacak = float(position['positionAmt'])
                kapatilacak = abs(kapatilacak)
                if half == 1:
                    return close_half(symbol, counter, para, kapatilacak)  # yarısını kapattıktan sonra tamamını kapatmasın
                else:
                    continue
            else:
                break
        close_order = client.futures_create_order(
            symbol=symbol,
            side='SELL' if counter == "LONG" else 'BUY',  # Satış işlemi (Long pozisyonu kapatmak için)
            type='MARKET',  # Piyasadan anlık fiyatla işlem yapıyoruz
            quantity=(kapatilacak * 2) if 'kapatilacak' in locals() else 1,  # Pozisyon miktarı
            reduceOnly=True  # Acik long varsa kapar yoksa islem yapmaz
        )
        print(f"{counter} pozisyonu kapatıldı: {close_order}")
        return close_order
    except BinanceAPIException as e:
        print(f"API Hatası: {e.message}")


"""Baştan poziyon değerini 0 a eşitliyoruz ki pozisyon sinyallerini alsın."""
pozisyon = 0
Long_fiyat = None
Short_fiyat = None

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

        # Burda bu def in dışında olan pozisyon değerini başka değer tanımlamadan alıp değiştiriyoruz.
        posex = pd.read_excel("pozisyonlar_kayit.xlsx", header=None)
        pozisyon = int(posex.iloc[0, 7]) # 1. satır, 7. sutundeki veriyi int cinsincent oku.
        global Long_fiyat
        global Short_fiyat
        if Long_fiyat is None or Short_fiyat is None:  # bot yeniden başladıysa giriş fiyatını excelden al
            try:
                Long_fiyat = Long_fiyat or float(posex.iloc[0, 8])
                Short_fiyat = Short_fiyat or float(posex.iloc[0, 8])
            except:
                pass
        # Webhook'tan gelen JSON verisini alıyoruz
        data = request.get_json(silent=True)
        # Gelen veriyi konsola yazdırıyoruz
        print(f"Webhook'tan gelen veri: {data}")

        # Burada gelen veriye göre bir işlem yapabilirsiniz (örneğin, veriyi kaydetmek, bir işlem başlatmak vb.)
        if not data:
            print("Veri yok.")
        if data and ('event' in data):
            try:
                HALF = int(data['half'])
            except:
                print("Gerçek sinyal değil!(Test amaçlı olabilir)")
                abort(403)
            event = data['event']
            PRICE = data.get('price')

            futures_balance = client.futures_account_balance()
            for asset in futures_balance:
                if asset['asset'] == 'USDT':  # USDT bakiyesi
                    print(f"Futures hesabınızdaki USDT bakiyesi: {asset['balance']}")
                    para = float(asset['balance'])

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
                pass

# ((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((
# ))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))

            # LONG açıp-kapama
            if event == 'super_long_signal-BTC':
                if pozisyon != 0 and pozisyon != 4:  # 4 eth short için
                    print("Halihazırda açık olan bir pozisyon vardır!")
                    print("Mevcut pozisyon: ", pozisyon)

                elif pozisyon == 4:
                    print("ETH Short->BTC Long switch atıldı.")
                    sayfsa_excel.cell(row=1, column=8, value="0") # pozisyon = 0
                    pozisyon = 0
                    close_position(symbolETH, "SHORT", cikis_para, 0)
                    ticker = client.get_symbol_ticker(symbol="ETHUSDT")
                    cik_fiyat = float(ticker['price'])
                    Kazanc_yuzde = ((float(cik_fiyat) - Short_fiyat) / Short_fiyat) * (-100)
                    Short_Close_ETH = f"""ETHERIUM SHORT KAPAMA pozisyonu tetiklenmiştir!\nDurum: {"Tam kapama"}\nÇıkılan fiyat:{cik_fiyat}\n------------------------------------
                    Tahmini kazanç/kayıp:{str(round(Kazanc_yuzde, 2))}%\n({str(Short_fiyat)}-{cik_fiyat})\n------------------------------------\nÇıkış tipi: MARKET(Short)\nHesaptaki güncel para:{para}"""
                    send_telegram_message(Short_Close_ETH)
                    try:
                        Kayit("--ETH SHORT--", ["0","0","0"], ["0","0","0"], ["0","0","0"], "SHORT", Kazanc_yuzde)
                    except:
                        print("Kayıt yapılamadı.")
                        pass

                if pozisyon == 0:
                    print("BTC LONG sinyali tetiklendi.")
                    if open_position(symbolBTC, "LONG") is None:
                        send_telegram_message("BTC LONG pozisyonu açılamadı! Binance hatası için logu kontrol et.")
                        dosya_excel.save('pozisyonlar_kayit.xlsx')
                        return jsonify({"message": "Pozisyon açılamadı"}), 200
                    ticker = client.get_symbol_ticker(symbol="BTCUSDT")
                    PRICE = round(float(ticker['price']),2)
                    Long_Open = f"""BITCOIN LONG AÇMA pozisyonu tetiklenmiştir!\nAçılan fiyat: {PRICE}\nAlım tipi: MARKET(LONG)"""
                    Long_fiyat = round(float(PRICE), 2)
                    send_telegram_message(Long_Open)
                    try:
                        Kayit("++BTC LONG++", macd_list, rsi_list, volume_list, "---", 0)
                    except:
                        print("Kayıt yapılamadı.")
                        pass
                    print("Önce pozisyo: ", pozisyon)
                    sayfsa_excel.cell(row=1, column=8, value="1") # pozisyon = 1
                    sayfsa_excel.cell(row=1, column=9, value=Long_fiyat) # giriş fiyatı
                    dosya_excel.save('pozisyonlar_kayit.xlsx')
                    print("Sonra pozisyon: ", pozisyon)

            # - - - - - - - - - - - - - - - -Long Position BTC- - - - - - - - - - - - - - - - - - - - - - - - - - - - -
            # - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -
            # - - - - - - - - - - - - - - - -Long Position ETH- - - - - - - - - - - - - - - - - - - - - - - - - - - - -

            elif event == 'super_long_signal-ETH':
                print("ETH LONG sinyali tetiklendi.")
                if pozisyon != 0 and pozisyon != 3:  # 4 eth short için
                    print("Halihazırda açık olan bir pozisyon vardır!")
                    print("Mevcut pozisyon: ", pozisyon)

                if pozisyon == 3:
                    print("BTC Short->ETH Long switch atıldı.")
                    sayfsa_excel.cell(row=1, column=8, value="0") # pozisyon = 0
                    pozisyon = 0
                    close_position(symbolBTC, "SHORT", cikis_para, 0)
                    ticker = client.get_symbol_ticker(symbol="BTCUSDT")
                    cik_fiyat = round(float(ticker['price']),2)
                    Kazanc_yuzde = ((float(cik_fiyat) - Short_fiyat) / Short_fiyat) * (-100)
                    Short_Close_BTC = f"""BITCOIN SHORT KAPAMA pozisyonu tetiklenmiştir!\nDurum: {"Tam kapama"}\nÇıkılan fiyat:{cik_fiyat}\n------------------------------------
                    Tahmini kazanç/kayıp:{str(round(Kazanc_yuzde, 2))}%\n({str(Short_fiyat)}-{cik_fiyat})\n------------------------------------\nÇıkış tipi: MARKET(Short)\nHesaptaki güncel para:{para}"""
                    send_telegram_message(Short_Close_BTC)
                    try:
                        Kayit("--BTC SHORT--", ["0","0","0"], ["0","0","0"], ["0","0","0"], "SHORT", Kazanc_yuzde)
                    except:
                        print("Kayıt yapılamadı.")
                        pass

                if pozisyon == 0:
                    if open_position(symbolETH, "LONG") is None:
                        send_telegram_message("ETH LONG pozisyonu açılamadı! Binance hatası için logu kontrol et.")
                        dosya_excel.save('pozisyonlar_kayit.xlsx')
                        return jsonify({"message": "Pozisyon açılamadı"}), 200
                    ticker = client.get_symbol_ticker(symbol="ETHUSDT")
                    PRICE = round(float(ticker['price']),2)
                    Long_Open_ETH = f"""ETHERIUM LONG AÇMA pozisyonu tetiklenmiştir!\nAçılan fiyat: {PRICE}\nAlım tipi: MARKET(LONG)"""
                    Long_fiyat = round(float(PRICE), 2)
                    send_telegram_message(Long_Open_ETH)
                    try:
                        Kayit("++ETH LONG++", macd_list, rsi_list, volume_list, "---", 0)
                        pass
                    except:
                        print("Kayıt yapılamadı.")
                        pass
                    print("Önce pozisyo: ", pozisyon)
                    sayfsa_excel.cell(row=1, column=8, value="2") # pozisyon = 2
                    sayfsa_excel.cell(row=1, column=9, value=Long_fiyat) # giriş fiyatı
                    dosya_excel.save('pozisyonlar_kayit.xlsx')
                    print("Sonra pozisyon: ", pozisyon)


# \\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\OPEN\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\
# /////////////////////////////////////////////////CLOSE////////////////////////////////////////////////////////////////


            # LONG close sinyali
            elif event == 'super_long_close-BTC':
                print("BTC LONG close sinyali tetiklendi.")
                if pozisyon != 1:
                    print("Halihazırda öyle bir pozisyon yoktur!")
                    print("Mevcut pozisyon: ", pozisyon)
                else:
                    close_position(symbolBTC, "LONG", cikis_para, HALF)
                    ticker = client.get_symbol_ticker(symbol="BTCUSDT")
                    PRICE = round(float(ticker['price']),2)
                    Kazanc_yuzde = ((float(PRICE) - Long_fiyat) / Long_fiyat) * 100
                    Long_Close_BTC = f"""BITCOIN LONG KAPAMA pozisyonu tetiklenmiştir!\nDurum: {"Yarım kapama" if HALF == 1 else "Tam kapama"}\nÇıkılan fiyat:{PRICE}\n------------------------------------
                    Tahmini kazanç/kayıp: {str(round(Kazanc_yuzde, 2))}%\n({str(Long_fiyat)}-{PRICE})\n------------------------------------\nÇıkış tipi: MARKET(LONG)\nHesaptaki güncel para:{para}"""
                    send_telegram_message(Long_Close_BTC)
                    try:
                        Kayit("--BTC LONG--", macd_list, rsi_list, volume_list, "LONG", Kazanc_yuzde)
                        pass
                    except:
                        print("Kayıt yapılamadı.")
                        pass
                    if HALF == 0:
                        print("Önce pozisyon: ", pozisyon)
                        sayfsa_excel.cell(row=1, column=8, value="0") # pozisyon = 0
                        dosya_excel.save('pozisyonlar_kayit.xlsx')
                        print("Sonra pozisyon: ", pozisyon)

            # Long close BTC
            # ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
            # Long close ETH

            elif event == 'super_long_close-ETH':
                print("ETH LONG close sinyali tetiklendi.")
                if pozisyon != 2:
                    print("Halihazırda öyle bir pozisyon yoktur!")
                    print("Mevcut pozisyon: ", pozisyon)
                else:
                    close_position(symbolETH, "LONG", cikis_para, HALF)
                    ticker = client.get_symbol_ticker(symbol="ETHUSDT")
                    PRICE = round(float(ticker['price']),2)
                    Kazanc_yuzde = ((float(PRICE) - Long_fiyat) / Long_fiyat) * 100
                    Long_Close_ETH = f"""ETHERIUM LONG KAPAMA pozisyonu tetiklenmiştir!\nDurum: {"Yarım kapama" if HALF == 1 else "Tam kapama"}\nÇıkılan fiyat:{PRICE}\n------------------------------------
                    Tahmini kazanç/kayıp:{str(round(Kazanc_yuzde, 2))}%\n({str(Long_fiyat)}-{PRICE})\n------------------------------------\nÇıkış tipi: MARKET(LONG)\nHesaptaki güncel para:{para}"""
                    try:
                        send_telegram_message(Long_Close_ETH)
                    except:
                        print("mesaj atılamadı")
                    try:
                        Kayit("--ETH LONG--", macd_list, rsi_list, volume_list, "LONG", Kazanc_yuzde)
                    except:
                        pass
                    if HALF == 0:
                        print("Önce pozisyon: ", pozisyon)
                        sayfsa_excel.cell(row=1, column=8, value="0") # pozisyon = 0
                        dosya_excel.save('pozisyonlar_kayit.xlsx')
                        print("Sonra pozisyon: ", pozisyon)



#LONG-LONG-LONG-LONG-LONG-LONG-LONG-LONG-LONG-LONG-LONG-LONG-LONG-LONG-LONG-LONG-LONG-LONG-LONG-LONG-LONG-LONG-LONG-LONG
# \\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\
# //////////////////////////////////////////////////////////////////////////////////////////////////////////////////////
#SHORT-SHORT-SHORT-SHORT-SHORT-SHORT-SHORT-SHORT-SHORT-SHORT-SHORT-SHORT-SHORT-SHORT-SHORT-SHORT-SHORT-SHORT-SHORT-SHORT



            # SHORT açıp-kapama
            elif event == 'super_short_signal-BTC':
                print("BTC SHORT sinyali tetiklendi.")
                if pozisyon != 0 and pozisyon != 2:  # 4 eth short için
                    print("Halihazırda açık olan bir pozisyon vardır!")
                    print("Mevcut pozisyon: ", pozisyon)

                if pozisyon == 2:
                    print("ETH Long->BTC Short switch atıldı.")
                    sayfsa_excel.cell(row=1, column=8, value="0") # pozisyon = 0
                    pozisyon = 0
                    close_position(symbolETH, "LONG", cikis_para, 0)
                    ticker = client.get_symbol_ticker(symbol="ETHUSDT")
                    cik_fiyat = float(ticker['price'])
                    Kazanc_yuzde = ((float(cik_fiyat) - Long_fiyat) / Long_fiyat) * 100
                    Long_Close_ETH = f"""ETHERIUM LONG KAPAMA pozisyonu tetiklenmiştir!\nDurum: {"Tam kapama"}\nÇıkılan fiyat:{cik_fiyat}\n------------------------------------
                    Tahmini kazanç/kayıp:{str(round(Kazanc_yuzde, 2))}%\n({str(Long_fiyat)}-{cik_fiyat})\n------------------------------------\nÇıkış tipi: MARKET(LONG)\nHesaptaki güncel para:{para}"""
                    try:
                        send_telegram_message(Long_Close_ETH)
                    except:
                        print("mesaj atılamadı")
                    try:
                        Kayit("--ETH LONG--", ["0","0","0"], ["0","0","0"], ["0","0","0"], "LONG", Kazanc_yuzde)
                    except:
                        pass

                if pozisyon == 0:
                    if open_position(symbolBTC, "SHORT") is None:
                        send_telegram_message("BTC SHORT pozisyonu açılamadı! Binance hatası için logu kontrol et.")
                        dosya_excel.save('pozisyonlar_kayit.xlsx')
                        return jsonify({"message": "Pozisyon açılamadı"}), 200
                    ticker = client.get_symbol_ticker(symbol="BTCUSDT")
                    PRICE = round(float(ticker['price']),2)
                    Short_Open_BTC = f"""BITCOIN SHORT AÇMA pozisyonu tetiklenmiştir!\nAçılan fiyat: {PRICE}\nAlım tipi: MARKET(SHORT)"""
                    Short_fiyat = round(float(PRICE), 2)
                    send_telegram_message(Short_Open_BTC)
                    try:
                        Kayit("++BTC SHORT++", macd_list, rsi_list, volume_list, "---", 0)
                    except:
                        print("Kayıt yapılamadı.")
                        pass
                    print("Önce pozisyon: ", pozisyon)
                    sayfsa_excel.cell(row=1, column=8, value="3") # pozisyon = 3
                    sayfsa_excel.cell(row=1, column=9, value=Short_fiyat) # giriş fiyatı
                    dosya_excel.save('pozisyonlar_kayit.xlsx')
                    print("Sonra pozisyon: ", pozisyon)

            # - - - - - - - - - - - - - - - -Short Position BTC- - - - - - - - - - - - - - - - - - - - - - - - - - - - -
            # - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -
            # - - - - - - - - - - - - - - - -Short Position ETH- - - - - - - - - - - - - - - - - - - - - - - - - - - - -

            elif event == 'super_short_signal-ETH':
                print("ETH SHORT sinyali tetiklendi.")
                if pozisyon != 0 and pozisyon != 1:  # 4 eth short için
                    print("Halihazırda açık olan bir pozisyon vardır!")
                    print("Mevcut pozisyon: ", pozisyon)

                if pozisyon == 1:
                    print("BTC Long->ETH Short switch atıldı.")
                    sayfsa_excel.cell(row=1, column=8, value="0") # pozisyon = 0
                    pozisyon = 0
                    close_position(symbolBTC, "LONG", cikis_para, 0)
                    ticker = client.get_symbol_ticker(symbol="BTCUSDT")
                    cik_fiyat = float(ticker['price'])
                    Kazanc_yuzde = ((float(cik_fiyat) - Long_fiyat) / Long_fiyat) * 100
                    Long_Close_BTC = f"""BITCOIN LONG KAPAMA pozisyonu tetiklenmiştir!\nDurum: {"Tam kapama"}\nÇıkılan fiyat:{cik_fiyat}\n------------------------------------
                    Tahmini kazanç/kayıp: {str(round(Kazanc_yuzde, 2))}%\n({str(Long_fiyat)}-{cik_fiyat})\n------------------------------------\nÇıkış tipi: MARKET(LONG)\nHesaptaki güncel para:{para}"""
                    send_telegram_message(Long_Close_BTC)
                    try:
                        Kayit("--BTC LONG--", ["0","0","0"], ["0","0","0"], ["0","0","0"], "LONG", Kazanc_yuzde)
                        pass
                    except:
                        print("Kayıt yapılamadı.")
                        pass

                if pozisyon == 0:
                    if open_position(symbolETH, "SHORT") is None:
                        send_telegram_message("ETH SHORT pozisyonu açılamadı! Binance hatası için logu kontrol et.")
                        dosya_excel.save('pozisyonlar_kayit.xlsx')
                        return jsonify({"message": "Pozisyon açılamadı"}), 200
                    ticker = client.get_symbol_ticker(symbol="ETHUSDT")
                    PRICE = round(float(ticker['price']),2)
                    Short_Open_ETH = f""" ETHERIUM SHORT AÇMA pozisyonu tetiklenmiştir!\nAçılan fiyat: {PRICE}\nAlım tipi: MARKET(SHORT)"""
                    Short_fiyat = round(float(PRICE), 2)
                    send_telegram_message(Short_Open_ETH)
                    try:
                        Kayit("++ETH SHORT++", macd_list, rsi_list, volume_list, "---", 0)
                    except:
                        print("Kayıt yapılamadı.")
                        pass
                    print("Önce pozisyon: ", pozisyon)
                    sayfsa_excel.cell(row=1, column=8, value="4") # pozisyon = 4
                    sayfsa_excel.cell(row=1, column=9, value=Short_fiyat) # giriş fiyatı
                    dosya_excel.save('pozisyonlar_kayit.xlsx')
                    print("Sonra pozisyon: ", pozisyon)


# \\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\OPEN\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\\
# /////////////////////////////////////////////////CLOSE////////////////////////////////////////////////////////////////


            # SHORT close sinyali
            elif event == 'super_short_close-BTC':
                print("BTC SHORT close sinyali tetiklendi.")
                if pozisyon != 3:
                    print("Halihazırda öyle bir pozisyon yoktur!")
                    print("Mevcut pozisyon: ", pozisyon)
                else:
                    close_position(symbolBTC, "SHORT", cikis_para, HALF)
                    ticker = client.get_symbol_ticker(symbol="BTCUSDT")
                    PRICE = round(float(ticker['price']),2)
                    Kazanc_yuzde = ((float(PRICE) - Short_fiyat) / Short_fiyat) * (-100)
                    Short_Close_BTC = f"""BITCOIN SHORT KAPAMA pozisyonu tetiklenmiştir!\nDurum: {"Yarım kapama" if HALF == 1 else "Tam kapama"}\nÇıkılan fiyat:{PRICE}\n------------------------------------
                    Tahmini kazanç/kayıp:{str(round(Kazanc_yuzde, 2))}%\n({str(Short_fiyat)}-{PRICE})\n------------------------------------\nÇıkış tipi: MARKET(Short)\nHesaptaki güncel para:{para}"""
                    send_telegram_message(Short_Close_BTC)
                    try:
                        Kayit("--BTC SHORT--", macd_list, rsi_list, volume_list, "SHORT", Kazanc_yuzde)
                    except:
                        print("Kayıt yapılamadı.")
                        pass
                    if HALF == 0:
                        print("Önce pozisyon: ", pozisyon)
                        sayfsa_excel.cell(row=1, column=8, value="0") # pozisyon = 0
                        dosya_excel.save('pozisyonlar_kayit.xlsx')
                        print("Sonra pozisyon: ", pozisyon)

            # Short close BTC
            # ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
            # Short close ETH

            elif event == 'super_short_close-ETH':
                print("ETH SHORT close sinyali tetiklendi.")
                if pozisyon != 4:
                    print("Halihazırda öyle bir pozisyon yoktur!")
                    print("Mevcut pozisyon: ", pozisyon)
                else:
                    close_position(symbolETH, "SHORT", cikis_para, HALF)
                    ticker = client.get_symbol_ticker(symbol="ETHUSDT")
                    PRICE = round(float(ticker['price']),2)
                    Kazanc_yuzde = ((float(PRICE) - Short_fiyat) / Short_fiyat) * (-100)
                    Short_Close_ETH = f"""ETHERIUM SHORT KAPAMA pozisyonu tetiklenmiştir!\nDurum: {"Yarım kapama" if HALF == 1 else "Tam kapama"}\nÇıkılan fiyat:{PRICE}\n------------------------------------
                    Tahmini kazanç/kayıp:{str(round(Kazanc_yuzde, 2))}%\n({str(Short_fiyat)}-{PRICE})\n------------------------------------\nÇıkış tipi: MARKET(Short)\nHesaptaki güncel para:{para}"""
                    send_telegram_message(Short_Close_ETH)
                    try:
                        Kayit("--ETH SHORT--", macd_list, rsi_list, volume_list, "SHORT", Kazanc_yuzde)
                    except:
                        print("Kayıt yapılamadı.")
                        pass
                    if HALF == 0:
                        print("Önce pozisyon: ", pozisyon)
                        sayfsa_excel.cell(row=1, column=8, value="0") # pozisyon = 0
                        dosya_excel.save('pozisyonlar_kayit.xlsx')
                        print("Sonra pozisyon: ", pozisyon)

# ((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((
# ))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))

            else:
                print("Başka bir event türü.")
        else:
            print("Veri içinde 'event' bulunamadı.")

        # API başarılı yanıt döndürüyoruz
        return jsonify({"message": "Webhook alındı"}), 200


"""Sunucu"""
# Flask sunucusunu çalıştırma
if __name__ == '__main__':
    app.run(debug=False, host='0.0.0.0', port=8080)  # Sunucu 8080 portunda çalışacak