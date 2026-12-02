# TradingView → Crypto Futures Bot

A Flask server that receives **TradingView alerts** through a webhook and opens or closes **futures positions on any coin and any exchange that supports leverage** (Binance, Bybit, OKX, Bitget, ...). The coin and the exchange come in the webhook message. Every trade is sent to a **Telegram** group and written to an Excel file. A second bot lets you control it from Telegram (`/stop`, `/cont`, `/close`, `/set`, `/durum`).

> TradingView alarmlarını webhook ile alıp istenen borsada, istenen coinde kaldıraçlı pozisyon açan/kapatan, Telegram'a bildirim atan ve Telegram'dan yönetilebilen bot.

```
TradingView alert ──► https://<tunnel or server>/webhook?key=... ──► ESS_TRADING_3.0.py ──► Binance / Bybit / OKX ...
                                                                          │
                                                       Telegram group ◄───┴──► pozisyonlar_kayit.xlsx
                                                             ▲                        ▲
                                                             └── Telegram_ess_bot_3.0.py ─┘  (/stop /cont /close /set)
```

> ⚠️ This bot trades with **real money** and uses **10x leverage** with 95% of the USDT balance. Start with the exchange's testnet (`BINANCE_TESTNET=1`). This is not financial advice.

## Versions

| Version | Files | Coins | Exchanges |
|---|---|---|---|
| **3.0** (use this) | `ESS_TRADING_3.0.py`, `Telegram_ess_bot_3.0.py` | Any coin with a USDT perpetual contract | Any exchange in [ccxt](https://github.com/ccxt/ccxt) that supports leverage |
| 2.7 (old) | `eski/ESS_TRADING_2.7.py`, `eski/Telegram_ess_bot.py` | BTC, ETH | Binance only |

3.0 has the same structure as 2.7. The only difference in the webhook is that `coin` and `exchange` are required.

## What you need

| | Cost | Needed for |
|---|---|---|
| A futures account on an exchange (Binance, Bybit, OKX, ...) | Free (testnet: free, fake money) | Trading |
| TradingView **Essential** plan or higher, with 2-factor authentication on | Paid | Webhook alerts (the free plan can't send them) |
| Telegram | Free | Messages and commands (optional) |
| Cloudflare Tunnel on your own computer **or** a Hetzner server | Free / about 4–6 € a month | Giving the bot an address TradingView can reach |

Order of setup: **Setup → Telegram → tunnel or server → TradingView alert.**

## How it works

- Only **one position** is open at a time. Its state is kept in cell `H1` of `pozisyonlar_kayit.xlsx` (the entry price in `I1`):

  | Value | Meaning |
  |---|---|
  | `0` | No position, waiting for a signal |
  | `binance\|SOL\|LONG` | This position is open (exchange, coin, direction) |
  | `5` | Bot stopped from Telegram (`/stop`) |

- **Position size:** 95% of the free USDT balance × leverage (default 10x). The bot converts it to the exchange's contract size (e.g. 1 contract = 0.1 SOL on MEXC, 1000 DOGE on OKX).
- **Switch:** if a position is open on another coin (or another exchange) in the opposite direction, the bot closes it and opens the new one. A signal in the same direction, or on the same coin, is ignored until the open position is closed.
- **Half close:** a close signal with `"half": 1` closes half of the position, `"half": 0` closes all of it.
- Each trade is written to Excel with the MACD, RSI and volume of the last 3 bars and the profit/loss %.

## Exchanges

The exchange name is written as in ccxt. These were checked with live market data (symbols, contract sizes, leverage support). Orders were only tested against a fake exchange in `tests/`.

| `exchange` | Testnet (`_TESTNET=1`) | Passphrase (`_API_PASSWORD`) |
|---|---|---|
| `binance` | ✅ [testnet.binancefuture.com](https://testnet.binancefuture.com) | – |
| `bybit` | ✅ | – |
| `okx` | ✅ (demo trading) | ✅ |
| `bitget` | ✅ (demo trading) | ✅ |
| `bingx` | ✅ | – |
| `kucoinfutures` | – | ✅ |
| `mexc` | – | – (MEXC limits futures trading over the API for most accounts) |

The coin name must be the one the exchange uses. For example PEPE is `1000PEPE` on Binance. If the coin has no USDT perpetual contract on that exchange, the bot sends a Telegram message and does nothing.

## Setup

```bash
git clone https://github.com/ESS-projects/tradingview-futures-bot.git
cd tradingview-futures-bot
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                # Windows: copy .env.example .env
```

Fill in `.env`:

| Key | What to write |
|---|---|
| `BINANCE_API_KEY`, `BINANCE_API_SECRET` | Binance → Profile → API Management → Create API. Tick **Enable Futures**. For the testnet, get keys from [testnet.binancefuture.com](https://testnet.binancefuture.com) |
| `BINANCE_TESTNET` | `1` = testnet (fake money), `0` = real account |
| `BYBIT_API_KEY`, `OKX_API_KEY`, ... | Same for every exchange you use: `<EXCHANGE>_API_KEY`, `<EXCHANGE>_API_SECRET`, `<EXCHANGE>_TESTNET`, and `<EXCHANGE>_API_PASSWORD` for OKX, Bitget and KuCoin. Give the key **futures trading** permission |
| `LEVERAGE` | Default leverage, `10` if empty. A webhook can override it with `"leverage"` |
| `TELEGRAM_TOKEN`, `TELEGRAM_CHAT_ID` | See [Telegram](#telegram) below. Leave empty if you don't want messages |
| `WEBHOOK_KEY` | Any long random text. It goes into the webhook URL so nobody else can send signals |
| `ALLOWED_IPS` | Requests from these IPs are shown in the log. `127.0.0.1` is enough |

The futures account must be in **One-way mode** (not Hedge mode) on every exchange you use. On Binance: Futures → ⚙️ → Position Mode.

Run (two terminals):

```bash
python ESS_TRADING_3.0.py          # webhook server on port 8080
python Telegram_ess_bot_3.0.py     # Telegram commands (optional)
pytest                             # tests with a fake exchange, no real orders
```

The old version runs the same way: `python eski/ESS_TRADING_2.7.py` and `python eski/Telegram_ess_bot.py`. Don't run both versions with the same Excel file.

If a setting is missing in `.env`, the bot prints which one (`WEBHOOK_KEY` at start, exchange keys when a signal for that exchange comes). `pozisyonlar_kayit.xlsx` is created from the empty template on the first run.

## Telegram

**1. Create the bot**
1. In Telegram, open **@BotFather** and send `/newbot`.
2. Give it a name and a username ending in `bot` (e.g. `my_trade_bot`).
3. BotFather gives a token like `123456789:AAH...`. Put it in `TELEGRAM_TOKEN`.

**2. Create the group and find the chat ID**
1. Create a new group and add your bot to it.
2. Send `/start` in the group.
3. Open this page in the browser (with your token):
   `https://api.telegram.org/bot<TELEGRAM_TOKEN>/getUpdates`
4. Find `"chat":{"id":-100xxxxxxxxxx` and put that number (with the `-`) in `TELEGRAM_CHAT_ID`.

If the page shows `"result":[]`, send another message in the group and refresh. Do this before starting `Telegram_ess_bot_3.0.py`, because while the bot is running it reads the messages first.
To get the messages in a private chat instead of a group, write to the bot directly; the ID is then a positive number.

**3. Messages**
`ESS_TRADING_3.0.py` sends a message to this chat every time a position is opened or closed (price, profit/loss, balance).

**4. Commands** (`Telegram_ess_bot_3.0.py`, only work in the chat above)

| Command | What it does |
|---|---|
| `/help` | Lists the commands |
| `/durum` | Shows the open position and its entry price |
| `/stop` | Stops the bot. Signals are ignored, open positions stay open |
| `/cont` | Continues from the position the bot had before `/stop` |
| `/close` | Closes the bot's open position at market price and cancels its open orders |
| `/close bybit SOL` | Closes that position |
| `/set 0` | Tells the bot that no position is open |
| `/set binance SOL LONG 150.2` | Tells the bot this position is open (e.g. after you opened one by hand). The entry price is optional |

The old `eski/Telegram_ess_bot.py` has the same commands with `/set 0-4` (1–4 = BTC/ETH long/short).

## TradingView

Do this after the bot is running and you have an address from the [tunnel](#running-on-your-own-computer-cloudflare-tunnel) or the [server](#running-247-on-a-server-hetzner). TradingView only sends webhooks to ports **80** and **443**.

### Option A: the example indicator (easiest)

[`tradingview/ess_sinyal.pine`](tradingview/ess_sinyal.pine) opens a long when MACD crosses above its signal line and a short when it crosses below (filtered with RSI). It builds the JSON message itself with the chart's coin, so you don't have to write anything. It is a simple example, not a profitable strategy; change the conditions for your own.

1. Open a chart of the coin's perpetual contract on TradingView, e.g. **BINANCE:SOLUSDT.P**, and pick a timeframe (e.g. 15m).
2. At the bottom, open **Pine Editor**, delete what is there, paste the content of `ess_sinyal.pine` and click **Add to chart**.
   In the indicator's ⚙️ **Settings**, write the exchange to trade on (`binance`, `bybit`, `okx`, ...) and the leverage.
3. Click **Alert** (⏰) at the top. Set:
   - **Condition:** `ESS sinyal (örnek)` → **Any alert() function call**
   - **Expiration:** as late as possible (or open-ended)
4. In **Notifications**, tick **Webhook URL** and paste:
   `https://<your-address>/webhook?key=<WEBHOOK_KEY>`
5. Click **Create**. Repeat steps 1–5 for every coin you want to trade.

When the condition happens, the bot prints `Webhook'tan gelen veri: ...` and opens or closes the position.

### Option B: your own script

Make your script send the JSON below, either with `alert(message)` in Pine (then choose **Any alert() function call** as above), or by writing the JSON into the alert's **Message** box when you create an alert on a condition. Example message:

```json
{
  "event": "super_long_signal",
  "coin": "{{ticker}}",
  "exchange": "binance",
  "leverage": 10,
  "half": 0,
  "price": {{close}},
  "Macd": 0, "Macd1": 0, "Macd2": 0,
  "Rsi": 0, "Rsi1": 0, "Rsi2": 0,
  "volume": {{volume}}, "volume1": 0, "volume2": 0
}
```

| Field | Required | Meaning |
|---|---|---|
| `event` | ✅ | What to do, one of the 4 values below |
| `coin` | ✅ | `SOL`, `BTC`, `1000PEPE`... `SOLUSDT` and `SOLUSDT.P` also work, so `{{ticker}}` can be used |
| `exchange` | ✅ | `binance`, `bybit`, `okx`, `bitget`... (see [Exchanges](#exchanges)) |
| `leverage` | – | Leverage for this trade. If missing, `LEVERAGE` from `.env` (10) |
| `half` | ✅ | `1` = close half of the position, `0` = close all. Write `0` for open signals |
| `price` | – | Only for the log, the bot uses the live exchange price. `{{close}}` or `0` |
| `Macd`, `Rsi`, `volume` (+ `1`, `2`) | – | Indicator values of the last 3 bars, only written to Excel. You can send them from your script with `{{plot("name")}}`. **If you don't use them, write `0`** |

`event` values (the old style with the coin at the end, like `super_long_signal-BTC`, also works):

| Open | Close |
|---|---|
| `super_long_signal` | `super_long_close` |
| `super_short_signal` | `super_short_close` |

For the old version (2.7) the event must end with `-BTC` or `-ETH` and `coin`/`exchange` are not needed.

Test it without TradingView:

```bash
curl -X POST "http://localhost:8080/webhook?key=<WEBHOOK_KEY>" \
     -H "Content-Type: application/json" \
     -d '{"event": "super_long_signal", "coin": "SOL", "exchange": "binance", "half": 0}'
```

## Running on your own computer (Cloudflare Tunnel)

TradingView can't reach `localhost`. [Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/do-more-with-tunnels/trycloudflare/) gives your computer a free public **https** address, with no account and no port forwarding (like ngrok).

```bash
brew install cloudflared                          # Windows: winget install --id Cloudflare.cloudflared
                                                  # Linux:   see the Cloudflare docs for the .deb package
python ESS_TRADING_3.0.py                         # first terminal
cloudflared tunnel --url http://localhost:8080    # second terminal
```

It prints an address like `https://random-words.trycloudflare.com`. Your webhook URL is:

```
https://random-words.trycloudflare.com/webhook?key=<WEBHOOK_KEY>
```

The address changes every time `cloudflared` restarts, and the bot stops when the computer sleeps. For 24/7 trading use a server.

## Running 24/7 on a server (Hetzner)

A server keeps the bot running when your computer is off. The cheapest Hetzner server costs about 4–6 € a month and is billed by the hour, so trying it for a day costs a few cents.

**1. Rent the server**
1. Sign up at [hetzner.com/cloud](https://www.hetzner.com/cloud) and confirm your e-mail.
2. Add a payment method (credit card or PayPal). New accounts are sometimes asked for an ID photo or a small prepayment before the first server; this check can take a few hours.
3. Create an SSH key on your computer if you don't have one, and copy the public key:
   ```bash
   ssh-keygen -t ed25519            # press Enter for all questions
   cat ~/.ssh/id_ed25519.pub        # Windows: type %USERPROFILE%\.ssh\id_ed25519.pub
   ```
4. In the Cloud Console: **New project** → open it → **Add Server**:
   - **Location:** Germany or Finland
   - **Image:** Ubuntu 24.04
   - **Type:** Shared vCPU, the cheapest one (2 GB RAM is enough)
   - **Networking:** keep Public IPv4 on
   - **SSH keys:** **Add SSH key** → paste the key from step 3
   - **Create & Buy now**
5. After about a minute the server's IP address is shown. In your exchange's API settings, restrict the API key to this IP.

To stop paying, **delete** the server. A server that is only turned off is still billed.

**2. Install the bot**

```bash
ssh root@<SERVER_IP>
apt update && apt install -y python3-venv git nginx
git clone https://github.com/ESS-projects/tradingview-futures-bot.git /opt/tradebot
cd /opt/tradebot
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env && nano .env      # fill in, then Ctrl+O, Enter, Ctrl+X
```

**3. Run both bots as services** (they start again after a crash or reboot)

```bash
cat > /etc/systemd/system/tradebot.service <<'EOF'
[Unit]
Description=TradingView webhook bot
After=network-online.target

[Service]
WorkingDirectory=/opt/tradebot
ExecStart=/opt/tradebot/.venv/bin/python ESS_TRADING_3.0.py
Environment=PYTHONUNBUFFERED=1
Restart=always

[Install]
WantedBy=multi-user.target
EOF

sed -e 's/TradingView webhook bot/Telegram control bot/' -e 's/ESS_TRADING_3.0.py/Telegram_ess_bot_3.0.py/' \
    /etc/systemd/system/tradebot.service > /etc/systemd/system/telegrambot.service

systemctl daemon-reload
systemctl enable --now tradebot telegrambot
journalctl -u tradebot -f        # live log, Ctrl+C to quit
```

**4. Open port 80** (TradingView doesn't accept port 8080, nginx forwards 80 → 8080)

```bash
cat > /etc/nginx/sites-available/default <<'EOF'
server {
    listen 80;
    location /webhook {
        proxy_pass http://127.0.0.1:8080;
    }
}
EOF
systemctl restart nginx
ufw allow OpenSSH && ufw allow 80 && ufw --force enable
```

Webhook URL: `http://<SERVER_IP>/webhook?key=<WEBHOOK_KEY>`

If you have a domain, point it to the server and add HTTPS with `apt install -y certbot python3-certbot-nginx && certbot --nginx`. Without a domain you can also run `cloudflared tunnel --url http://localhost:8080` on the server to get an https address.

Update later with `cd /opt/tradebot && git pull && systemctl restart tradebot telegrambot`.

## Files

| File | |
|---|---|
| `ESS_TRADING_3.0.py` | Webhook server and trading logic, any coin and exchange |
| `Telegram_ess_bot_3.0.py` | Telegram commands |
| `eski/` | Old version 2.7 (BTC/ETH on Binance) |
| `tradingview/ess_sinyal.pine` | Example TradingView indicator that sends the signals |
| `ornek_pozisyonlar_kayit.xlsx` | Empty Excel template (`G1` = next row, `H1` = position, `I1` = entry price) |
| `tests/` | Tests with a fake exchange and fake Telegram, for both versions |

## License

[MIT](LICENSE)
