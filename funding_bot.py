import time
import requests
from datetime import datetime
from math import fabs

# ================== CẤU HÌNH ==================
# 👉 SỬA 3 DÒNG NÀY CHO PHÙ HỢP VỚI BẠN

TELEGRAM_BOT_TOKEN = "8322541470:AAHDpUNEgl2gKIVGm9TN9_zbkDp4Wt82eLE"
TELEGRAM_CHAT_ID = "-1002997259098"    

FUNDING_THRESHOLD = 0.0025    # 0.0025 = 0.25% (cực đoan)
FUNDING_JUMP      = 0.0005    # 0.0005 = 0.05% (mức "nhảy thêm" tối thiểu)
CHECK_INTERVAL    = 60        # check mỗi 60 giây (1 phút)

BINANCE_FUTURES_PREMIUM_API = "https://fapi.binance.com/fapi/v1/premiumIndex"


def get_all_funding():
    """
    Lấy funding rate tất cả cặp trên Binance Futures USDT-M.
    Không truyền symbol -> API trả về list.
    """
    resp = requests.get(BINANCE_FUTURES_PREMIUM_API, timeout=10)
    resp.raise_for_status()
    return resp.json()


def filter_extreme_pairs(data, threshold):
    """
    Lọc các cặp có |lastFundingRate| >= threshold
    Trả về list các dict: {symbol, rate, next_funding_time, price}
    """
    result = []
    for item in data:
        try:
            rate = float(item.get("lastFundingRate", 0.0))
        except (TypeError, ValueError):
            continue

        if fabs(rate) >= threshold:
            symbol = item.get("symbol", "")
            mark_price = item.get("markPrice", "")
            next_funding_ms = item.get("nextFundingTime")

            if next_funding_ms:
                dt = datetime.utcfromtimestamp(int(next_funding_ms) / 1000)
                next_funding = dt.strftime("%Y-%m-%d %H:%M UTC")
            else:
                next_funding = "N/A"

            result.append({
                "symbol": symbol,
                "rate": rate,
                "price": mark_price,
                "next_funding": next_funding
            })

    # Sắp xếp: funding lớn nhất (theo |rate|) nằm trên cùng
    result.sort(key=lambda x: fabs(x["rate"]), reverse=True)
    return result


def build_message(pairs, threshold, jump):
    """
    Format message:
    - nhóm funding âm / dương
    - hiển thị % funding + price + giờ funding
    - ghi rõ logic: vượt ngưỡng + nhảy thêm
    """
    if not pairs:
        return None

    positives = [p for p in pairs if p["rate"] > 0]
    negatives = [p for p in pairs if p["rate"] < 0]

    lines = []
    lines.append("📊 Binance Funding Alert")
    lines.append(f"- |funding| ≥ {threshold * 100:.2f}%")
    lines.append(f"- Nhảy thêm ≥ {jump * 100:.2f}% so với lần báo trước")
    lines.append("")

    if negatives:
        lines.append("🔻 *Negative funding (short crowded)*")
        for p in negatives:
            lines.append(
                f"- *{p['symbol']}*: `{p['rate'] * 100:.2f}%`  | Price ~ `{p['price']}`"
            )
        lines.append("")

    if positives:
        lines.append("🔺 *Positive funding (long crowded)*")
        for p in positives:
            lines.append(
                f"- *{p['symbol']}*: `{p['rate'] * 100:.2f}%`  | Price ~ `{p['price']}`"
            )
        lines.append("")

    # Lấy giờ funding của cặp top để tham chiếu
    top = pairs[0]
    lines.append(
        f"⏰ Next funding (theo {top['symbol']}): `{top['next_funding']}`"
    )
    lines.append("")
    lines.append("_Chỉ báo funding, KHÔNG phải lời khuyên đầu tư._")

    return "\n".join(lines)


def send_telegram_message(text):
    """
    Gửi message tới channel bằng Telegram Bot API.
    """
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "Markdown"
    }
    resp = requests.post(url, json=payload, timeout=10)
    resp.raise_for_status()
    return resp.json()


def main():
    print("✅ Funding bot started. Checking every", CHECK_INTERVAL, "seconds...")

    # Lưu funding đã báo lần gần nhất cho từng symbol
    last_reported_rate = {}   # ví dụ: {"BTCUSDT": 0.0031, "ETHUSDT": -0.0028, ...}

    while True:
        try:
            data = get_all_funding()
            extreme_pairs = filter_extreme_pairs(data, FUNDING_THRESHOLD)

            trigger_list = []

            for p in extreme_pairs:
                symbol = p["symbol"]
                current_rate = p["rate"]

                prev_rate = last_reported_rate.get(symbol)

                # 1) Nếu chưa từng báo symbol này -> báo luôn
                if prev_rate is None:
                    trigger_list.append(p)
                    last_reported_rate[symbol] = current_rate
                else:
                    # 2) Chỉ báo lại nếu nhảy thêm đủ lớn
                    if fabs(current_rate - prev_rate) >= FUNDING_JUMP:
                        trigger_list.append(p)
                        last_reported_rate[symbol] = current_rate

            # Option: dọn bớt những symbol không còn extreme khỏi last_reported_rate
            current_symbols = {p["symbol"] for p in extreme_pairs}
            for sym in list(last_reported_rate.keys()):
                if sym not in current_symbols:
                    del last_reported_rate[sym]

            if trigger_list:
                msg = build_message(trigger_list, FUNDING_THRESHOLD, FUNDING_JUMP)
                send_telegram_message(msg)
                print(f"[{datetime.utcnow()}] Sent alert for {len(trigger_list)} pairs.")
            else:
                print(f"[{datetime.utcnow()}] No strong jumps in funding.")

        except Exception as e:
            print("⚠️ Error:", e)

        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    main()
