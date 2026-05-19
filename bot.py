import os
import requests
import pandas as pd
import numpy as np
from groq import Groq

# ==========================================
# 1. CẤU HÌNH BIẾN MÔI TRƯỜNG (GITHUB SECRETS)
# ==========================================
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

# Khởi tạo Groq Client
groq_client = Groq(api_key=GROQ_API_KEY)

# Danh sách các cặp tiền cần quét trên OKX
COINS = ["BTC-USDT", "ETH-USDT", "SOL-USDT", "BNB-USDT"]

# ==========================================
# 2. LẤY DỮ LIỆU TỪ OKX API
# ==========================================
def get_okx_candles(inst_id, bar="30m", limit=100):
    """ Lấy dữ liệu nến lịch sử từ sàn OKX """
    url = f"https://www.okx.com/api/v5/market/candles?instId={inst_id}&bar={bar}&limit={limit}"
    try:
        response = requests.get(url, timeout=10)
        data = response.json()
        if data.get("code") == "0":
            df = pd.DataFrame(data["data"], columns=[
                'ts', 'open', 'high', 'low', 'close', 'vol', 'volCcy', 'confirm'
            ])
            for col in ['open', 'high', 'low', 'close', 'vol', 'volCcy']:
                df[col] = df[col].astype(float)
            return df.iloc[::-1].reset_index(drop=True)
    except Exception as e:
        print(f"Lỗi lấy dữ liệu OKX của {inst_id} ({bar}): {e}")
    return None

# ==========================================
# 3. HÀM TÍNH TOÁN KỸ THUẬT (FIBO, WYCKOFF, VOL)
# ==========================================
def analyze_coin_data(coin, df_m30, df_h4):
    if df_m30 is None or df_h4 is None:
        return f"- {coin}: Thiếu dữ liệu phân tích.\n"

    # --- Phân tích Xu hướng 4H ---
    current_price = df_h4['close'].iloc[-1]
    high_4h = df_h4['high'].max()
    low_4h = df_h4['low'].min()
    
    # Tính Fibonacci Retracement trên khung 4H (Đo từ Đỉnh - Đáy)
    diff = high_4h - low_4h
    fibo_382 = high_4h - diff * 0.382
    fibo_500 = high_4h - diff * 0.500
    fibo_618 = high_4h - diff * 0.618

    # --- Phân tích Khối lượng & Dòng tiền trên M30 ---
    avg_vol_m30 = df_m30['vol'].iloc[-21:-1].mean()
    last_vol_m30 = df_m30['vol'].iloc[-1]
    vol_status = "Đột biến (Vol lớn)" if last_vol_m30 > avg_vol_m30 * 1.5 else "Bình thường"

    # Định vị cấu trúc Wyckoff rút gọn (Spread giá và Volume)
    last_close = df_m30['close'].iloc[-1]
    last_open = df_m30['open'].iloc[-1]
    spread = abs(last_close - last_open)
    total_range = df_m30['high'].iloc[-1]
    
    wyckoff_signal = "Đi ngang tích lũy/Hấp thụ cung cầu"
    if last_vol_m30 > avg_vol_m30 * 1.3:
        if last_close > last_open and spread < total_range * 0.4:
            wyckoff_signal = "Effort vs Result (Nỗ lực tăng nhưng bị ép bán đè - Tiềm ẩn phân phối ngắn hạn)"
        elif last_close > last_open:
            wyckoff_signal = "Sign of Strength (Lực mua gom đẩy giá mạnh mẽ)"
        elif last_close < last_open:
            wyckoff_signal = "Sign of Weakness (Áp lực kích hoạt bán tháo tháo chạy)"

    # Chuẩn hóa dữ liệu thô của đồng coin này thành chuỗi văn bản ngắn gọn
    coin_report = f"""
    + Đồng coin: {coin}
      - Giá hiện tại: {current_price} USDT
      - Biên độ 4H: Cao nhất {high_4h} | Thấp nhất {low_4h}
      - Các mốc Fibo 4H: 0.382 ({fibo_382:.2f}) | 0.500 ({fibo_500:.2f}) | 0.618 ({fibo_618:.2f})
      - Dòng tiền M30: Vol hiện tại {last_vol_m30:.1f} (Trung bình: {avg_vol_m30:.1f}) -> Trạng thái: {vol_status}
      - Tín hiệu Wyckoff: {wyckoff_signal}
    """
    return coin_report

# ==========================================
# 4. GỌI GROQ AI ĐỂ ĐỌC TOÀN BỘ XU HƯỚNG
# ==========================================
def ask_groq_ai(full_market_report):
    prompt = f"""
    Bạn là một chuyên gia phân tích kỹ thuật Crypto cao cấp, thành thạo lý thuyết Wyckoff và tỷ lệ Fibonacci Retracement.
    Dưới đây là báo cáo dữ liệu kỹ thuật thô của các đồng coin lớn (BTC, ETH, SOL, BNB):
    {full_market_report}

    Hãy tổng hợp và viết một bài nhận định thị trường chung gửi lên nhóm Telegram:
    1. Đánh giá nhanh xu hướng chung của thị trường (Tổng quan thị trường đang Bullish, Bearish hay Sideway).
    2. Đi sâu nhận định ngắn cho từng đồng coin (Vị trí giá so với mốc Fibo 4H + trạng thái dòng tiền/Wyckoff trên M30).
    3. Đưa ra kịch bản hành động hoặc vùng giá cần chú ý cho từng đồng coin.
    
    Yêu cầu: Viết bằng tiếng Việt, định dạng rõ ràng (sử dụng dấu gạch đầu dòng, emoji 📈, 📉, 🎯 phù hợp), súc tích dễ hiểu, tránh viết lan man dông dài.
    """
    try:
        completion = groq_client.chat.completions.create(
            model="llama3-8b-8192",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2, # Giữ mức độ phân tích logic cao, ít sáng tạo linh tinh
            max_tokens=1000
        )
        return completion.choices[0].message.content
    except Exception as e:
        return f"Lỗi xử lý AI từ Groq: {e}"

# ==========================================
# 5. GỬI TIN NHẮN ĐẾN TELEGRAM
# ==========================================
def send_telegram_message(text):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "Markdown"
    }
    requests.post(url, json=payload, timeout=10)

# ==========================================
# KHỞI CHẠY CHÍNH (MAIN ENTRY)
# ==========================================
if __name__ == "__main__":
    full_report = "=== BÁO CÁO DỮ LIỆU THỊ TRƯỜNG TOÀN DIỆN ===\n"
    
    for coin in COINS:
        print(f"Đang quét dữ liệu {coin} từ OKX...")
        df_m30 = get_okx_candles(inst_id=coin, bar="30m", limit=100)
        df_h4 = get_okx_candles(inst_id=coin, bar="4h", limit=100)
        
        # Tính toán kỹ thuật và gộp vào báo cáo lớn
        coin_analysis = analyze_coin_data(coin, df_m30, df_h4)
        full_report += coin_analysis

    print("\nĐang gửi toàn bộ dữ liệu sang Groq AI phân tích...")
    ai_analysis_result = ask_groq_ai(full_report)
    
    print("Gửi bài nhận định tổng hợp về Telegram...")
    send_telegram_message(ai_analysis_result)
    print("Hoàn thành quy trình thành công!")
