import ccxt
from telegram.ext import ApplicationBuilder, CommandHandler, filters
import openpyxl
import os
import shutil
from dotenv import load_dotenv

load_dotenv()

"""ESS_TRADING_3.0 için Telegram kontrol paneli (her coin ve borsa)."""

# ilk çalıştırmada eksik ayar varsa anlaşılır şekilde söyle
eksik = [ad for ad in ["TELEGRAM_TOKEN", "TELEGRAM_CHAT_ID"] if not os.getenv(ad)]
if eksik:
    print(f".env dosyasında eksik ayar var: {', '.join(eksik)}\nREADME'deki Setup kısmına bak.")
    exit()
if not os.path.exists("pozisyonlar_kayit.xlsx"):  # ilk çalıştırmada boş şablondan oluştur
    shutil.copy("ornek_pozisyonlar_kayit.xlsx", "pozisyonlar_kayit.xlsx")

"""Telegram API ve chat ID"""
TOKEN = os.getenv("TELEGRAM_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
app = ApplicationBuilder().token(TOKEN).build()

borsalar = {}

# dosyaya kayıt
dosya_excel = openpyxl.load_workbook("pozisyonlar_kayit.xlsx")
sayfsa_excel = dosya_excel.active


def excel_yukle():  # trade botu da bu dosyaya yazdığı için her seferinde yeniden oku
    global dosya_excel, sayfsa_excel
    dosya_excel = openpyxl.load_workbook("pozisyonlar_kayit.xlsx")
    sayfsa_excel = dosya_excel.active


def pozisyon_oku():
    excel_yukle()
    return str(sayfsa_excel.cell(row=1, column=8).value or "0")


def pozisyon_yaz(deger, giris=None):
    excel_yukle()
    sayfsa_excel.cell(row=1, column=8, value=deger)
    if giris is not None:
        sayfsa_excel.cell(row=1, column=9, value=giris)
    dosya_excel.save('pozisyonlar_kayit.xlsx')


async def send_telegram_message(text):
    await app.bot.send_message(chat_id=CHAT_ID, text=text)


# ESS_TRADING_3.0'daki ile aynı
def borsa_baglan(ad):
    if ad in borsalar:
        return borsalar[ad]
    if ad not in ccxt.exchanges:
        print(f"{ad} diye bir borsa yok!")
        return None
    AD = ad.upper()
    if not os.getenv(f"{AD}_API_KEY") or not os.getenv(f"{AD}_API_SECRET"):
        print(f".env dosyasında {AD}_API_KEY ve {AD}_API_SECRET yok!")
        return None
    ayar = {'apiKey': os.getenv(f"{AD}_API_KEY"), 'secret': os.getenv(f"{AD}_API_SECRET"), 'options': {'defaultType': 'swap'}}
    if os.getenv(f"{AD}_API_PASSWORD"):
        ayar['password'] = os.getenv(f"{AD}_API_PASSWORD")
    borsa = getattr(ccxt, ad)(ayar)
    if os.getenv(f"{AD}_TESTNET") == "1":
        borsa.set_sandbox_mode(True)
    borsa.load_markets()
    borsalar[ad] = borsa
    return borsa


def kapat(borsa_adi, coin):
    borsa = borsa_baglan(borsa_adi)
    symbol = f"{coin}/USDT:USDT"
    if borsa is None or symbol not in borsa.markets:
        return f"{borsa_adi} {coin} bulunamadı."
    try:
        if borsa.has.get('cancelAllOrders'):
            borsa.cancel_all_orders(symbol)
        for position in borsa.fetch_positions([symbol]):
            miktar = float(position.get('contracts') or 0)
            if position['symbol'] == symbol and miktar != 0:
                borsa.create_order(symbol, 'market', 'sell' if position['side'] == 'long' else 'buy', miktar,
                                   params={'reduceOnly': True})
                return f"{borsa_adi} {coin} pozisyonu kapatildi"
        return "Suanda hicbir pozisyon yok..."
    except Exception as e:
        print(f"API Hatası: {e}")
        return f"Kapatılamadı: {e}"


# /close = botun açık pozisyonunu kapatır, /close bybit SOL = o pozisyonu kapatır
async def close_all_command(update, context):
    global value
    if context.args and len(context.args) == 2:
        borsa_adi, coin = context.args[0].lower(), context.args[1].upper()
    else:
        pozisyon = pozisyon_oku()
        if pozisyon == "5" and value:  # bot durdurulmuşsa durdurmadan önceki pozisyon
            pozisyon = value
            value = "0"
        if "|" not in pozisyon:
            await send_telegram_message("Suanda hicbir pozisyon yok...")
            return
        borsa_adi, coin, _ = pozisyon.split("|")
    msg = kapat(borsa_adi, coin)
    print(msg)
    await send_telegram_message(msg)
    if pozisyon_oku() != "5":
        pozisyon_yaz("0")  # pozisyon = 0


value = None
async def stop_command(update, context):
    global value
    msg = "Bot durduruldu."
    print(msg)
    await send_telegram_message(msg)
    if pozisyon_oku() != "5":  # iki kere /stop yazilirsa eski pozisyon kaybolmasin
        value = pozisyon_oku()
    pozisyon_yaz("5")


async def continue_command(update, context):
    global value
    if pozisyon_oku() != "5":
        await send_telegram_message("Bot zaten çalışıyor.")
        return
    if value is None:
        await send_telegram_message("Bot yeniden başladığı için eski pozisyon bilinmiyor. /set kullan.")
        return
    msg = "Bot devam ediyor."
    print(msg)
    await send_telegram_message(msg)
    pozisyon_yaz(value)


async def set_value(update, context):
    # /set 0  veya  /set binance SOL LONG  veya  /set binance SOL LONG 150.2 (giriş fiyatı)
    args = context.args or []
    if args == ["0"]:
        pozisyon_yaz("0")
        await update.message.reply_text("Pozisyon: 0 olarak guncellendi!")
    elif len(args) in (3, 4) and args[2].upper() in ("LONG", "SHORT") and args[0].lower() in ccxt.exchanges:
        deger = f"{args[0].lower()}|{args[1].upper()}|{args[2].upper()}"
        try:
            giris = float(args[3]) if len(args) == 4 else None
        except ValueError:
            await update.message.reply_text("Giriş fiyatı sayı olmalı!")
            return
        pozisyon_yaz(deger, giris)
        await update.message.reply_text(f"Pozisyon: {deger} olarak guncellendi!")
    else:
        await update.message.reply_text("Kullanım: /set 0  veya  /set <borsa> <coin> <LONG/SHORT> [giriş fiyatı]")


async def durum(update, context):
    pozisyon = pozisyon_oku()
    giris = sayfsa_excel.cell(row=1, column=9).value
    if pozisyon == "0":
        msg = "Açık pozisyon yok, sinyal bekleniyor."
    elif pozisyon == "5":
        msg = f"Bot durduruldu. (Önceki pozisyon: {value})"
    else:
        msg = f"Açık pozisyon: {pozisyon.replace('|', ' ')}\nGiriş fiyatı: {giris}"
    await send_telegram_message(msg)


async def help(update, context):
    msg = """Manuel olarak kontrol paneline Hos Geldiniz!\nKomutlar sirasiyla verilecektir
    /durum = Acik pozisyonu gosterir
    /stop = Botu durdurur
    /cont = Botu eski haliyle devam ettirir
    /close = Bottaki acik pozisyonu kapatir
    /close <borsa> <coin> = O pozisyonu kapatir (orn: /close bybit SOL)
    ---------------------------------------------
    /set 0 = Pozisyon yok olarak tanimlar, gelen sinyallere acik
    /set <borsa> <coin> <LONG/SHORT> [fiyat] = Bu pozisyonu acik olarak tanimlar ve close sinyali bekler
    (orn: /set binance SOL LONG 150.2)"""

    print(msg)
    await send_telegram_message(msg)


# komutlari sadece kendi grubumuz kullanabilsin
app.add_handler(CommandHandler("close", close_all_command, filters=filters.Chat(chat_id=int(CHAT_ID))))
app.add_handler(CommandHandler("stop", stop_command, filters=filters.Chat(chat_id=int(CHAT_ID))))
app.add_handler(CommandHandler("cont", continue_command, filters=filters.Chat(chat_id=int(CHAT_ID))))
app.add_handler(CommandHandler("set", set_value, filters=filters.Chat(chat_id=int(CHAT_ID))))
app.add_handler(CommandHandler("durum", durum, filters=filters.Chat(chat_id=int(CHAT_ID))))
app.add_handler(CommandHandler("help", help, filters=filters.Chat(chat_id=int(CHAT_ID))))

if __name__ == '__main__':
    app.run_polling()
