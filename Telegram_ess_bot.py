from binance.client import Client
from binance.exceptions import BinanceAPIException
import math
import time
from telegram.ext import ApplicationBuilder, CommandHandler
import threading
import asyncio
import openpyxl
import pandas as pd

# API keyleri
api_key = 'api_key'
api_gizli = 'api_secret'
# hesaba giris
client = Client(api_key, api_gizli)

"""Telegram API ve chat ID"""
TOKEN = "telegram token"
CHAT_ID = "ID"
app = ApplicationBuilder().token(TOKEN).build()

#dosyaya erisim
# dosyaya kayıt
dosya_excel = openpyxl.load_workbook("pozisyonlar_kayit.xlsx")
sayfsa_excel = dosya_excel.active
df = pd.read_excel("pozisyonlar_kayit.xlsx", header=None)
value = df.iloc[0, 6]  # 1. satır = index 0, 7. sütun = index 6

async def send_telegram_message(text):
    await app.bot.send_message(chat_id=CHAT_ID, text=text)


def open_position(symbol, position):
    try:
        futures_balance = client.futures_account_balance()
        for asset in futures_balance:
            if asset['asset'] == 'USDT':  # USDT bakiyesi
                print(f"Futures hesabınızdaki USDT bakiyesi: {asset['balance']}")
                USDT_miktar = asset['balance']
        # hassasiyet = 3 if symbol == "BTCUSDT" else 2 şimdilik gerek yok
        client.futures_change_leverage(symbol=symbol, leverage=10)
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

def close_position(symbol, counter, hedef):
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
            else:
                break
        #Burada limit kapatma islemi uygulanacak internetin gelmesi ile
        close_order = client.futures_create_order(
            symbol=symbol,
            side='SELL' if counter == "LONG" else 'BUY',  # Satış işlemi (Long pozisyonu kapatmak için)
            type='LIMIT',  # Piyasadan anlık fiyatla işlem yapıyoruz
            quantity=(kapatilacak) if 'kapatilacak' in locals() else 1,  # Pozisyon miktarı
            reduceOnly=True,  # Acik long varsa kapar yoksa islem yapmaz
            price = str(hedef),
            timeInForce = 'GTC'
        )
        print(f"{counter} pozisyonu kapatıldı: {close_order}")
        return close_order
    except BinanceAPIException as e:
        print(f"API Hatası: {e.message}")
async def start_command(update, context):
    global bot_running
    bot_running = True
    await send_telegram_message("Bot başlatıldı!")

async def close_all(symbol):
    msg = "Butun pozisyonlar kapatildi"
    print(msg)
    await send_telegram_message(msg)
    try:
        open_orders = client.get_open_orders(symbol=symbol)

        for order in open_orders:
            client.cancel_order(symbol=symbol, orderId=order['orderId'])
            #print(f"İptal edildi: Order ID {order['orderId']}")
    except:
        msg = "Suanda hicbir pozisyon yok..."
        print(msg)
        await send_telegram_message(msg)

async def close_all_command(update, context):
    msg = "Butun pozisyonlar kapatildi"
    print(msg)
    await send_telegram_message(msg)
    try:
        open_orders = client.get_open_orders(symbol=symbol)

        for order in open_orders:
            client.cancel_order(symbol=symbol, orderId=order['orderId'])
            # print(f"İptal edildi: Order ID {order['orderId']}")
        sayfsa_excel.cell(row=1, column=8, value="0")  # pozisyon = 0
        dosya_excel.save('pozisyonlar_kayit.xlsx')
    except:
        msg = "Suanda hicbir pozisyon yok..."
        print(msg)
        await send_telegram_message(msg)
        sayfsa_excel.cell(row=1, column=8, value="0")  # pozisyon = 0
        dosya_excel.save('pozisyonlar_kayit.xlsx')

value = 0
async def stop_command(update, context):
    global value
    msg = "Bot durduruldu."
    print(msg)
    await send_telegram_message(msg)
    # print(f"İptal edildi: Order ID {order['orderId']}")
    df = pd.read_excel("pozisyonlar_kayit.xlsx", header=None)
    value = df.iloc[0, 7]  # 1. satır = index 0, 8. sütun = index 7
    sayfsa_excel.cell(row=1, column=8, value="5")  # pozisyon = 0
    dosya_excel.save('pozisyonlar_kayit.xlsx')

async def continue_command(update, context):
    global value
    msg = "Bot durduruldu."
    print(msg)
    await send_telegram_message(msg)
    # print(f"İptal edildi: Order ID {order['orderId']}")
    # 1. satır = index 0, 8. sütun = index 7
    sayfsa_excel.cell(row=1, column=8, value=str(value))  # pozisyon = 0
    dosya_excel.save('pozisyonlar_kayit.xlsx')

async def set_value(update, context):
    try:
        # Kullanıcının girdiği argüman (mesela /set 3 yazarsa → "3")
        value = int(context.args[0])

        # Sadece 1 ile 4 arası sayı kabul et
        if 0 <= value <= 4:
            # Excel'e yaz (örnek: 1. satır, 7. sütun)
            sayfsa_excel.cell(row=1, column=8, value=value)
            dosya_excel.save("pozisyonlar_kayit.xlsx")

            await update.message.reply_text(f"Deger: {value} olarak guncellendi!")
        else:
            await update.message.reply_text("Lütfen 0 ile 4 arasında bir sayı girin!")
    except (IndexError, ValueError):
        await update.message.reply_text("Kullanım: /set <0-4 arası sayı>")

async def help(update, context):
    msg = """Manuel olarak kontrol paneline Hos Geldiniz!\nKomutlar sirasyiyla verilecektir
    /stop = Botu durdurur
    /cont = Botu eski haliyle devam ettirir
    /close = Bottaki butun acik pozisyonlari kapatir
    ---------------------------------------------
    /set <0-4> = Botu istedigin pozisyona sokar
    ↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓
    0 = Herhangi bir islem yok ve gelen isteklere acik
    1 = Bitcoin LONG pozisyonu acik olarak tanimlar ve close sinyali bekler
    2 = Etherium LONG pozisyonu acik olarak tanimlar ve close sinyali bekler
    3 = Bitcoin SHORT pozisyonu acik olarak tanimlar ve close sinyali bekler
    4 = Etherium SHORT pozisyonu acik olarak tanimlar ve close sinyali bekler"""

    print(msg)
    await send_telegram_message(msg)




symbol = " "
open_orders = client.get_open_orders()

try:
    for order in open_orders:
        symbol = order['symbol']
except:
    pass



#app.add_handler(CommandHandler("start", start_command))
app.add_handler(CommandHandler("close", close_all_command))
app.add_handler(CommandHandler("stop", stop_command))
app.add_handler(CommandHandler("cont", continue_command))
app.add_handler(CommandHandler("set", set_value))
app.add_handler(CommandHandler("help", help))

app.run_polling()
