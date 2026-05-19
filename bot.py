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
    url = f"https://www.okx.com/api/v5/market/candles?instId={inst_id}&bar={bar}&limit={limit}"
    try:
        response = requests.get(url, timeout=10)
        data = response.json()
        if data.get("code") == "0":
            df = pd.DataFrame(data["data"], columns=[
                'ts', 'open', 'high', 'low', 'close', 'vol', 'volCcy', 'confirm'
            ])
            for col in ['open', 'high', 'low', 'close', 'vol']:
                df[col] = df[col].astype(float)
            return df.iloc[::-1].reset_index(drop=True)
    except Exception as e:
        print(f"Lỗi lấy dữ liệu OKX của {inst_id} ({bar}): {e}")
    return None

# ==========================================
# 3. HÀM TÍNH TOÁN KỸ THUẬT & LỌC TÍN HIỆU
# ==========================================
def analyze_coin_data(coin, df_m30, df_h4):
    if df_m30 is None or df_h4 is None:
        return "", False

    has_signal = False  # Biến cờ hiệu phát hiện kèo

    # --- 3.1 Phân tích Xu hướng & Vùng Fibo Khung 4H ---
    current_price = df_h4['close'].iloc[-1]
    high_4h = df_h4['high'].max()
    low_4h = df_h4['low'].min()
    diff = high_4h - low_4h
    
    # Tính các mốc Fibonacci Retracement quan trọng
    fibo_382 = high_4h - diff * 0.382
    fibo_500 = high_4h - diff * 0.500
    fibo_618 = high_4h - diff * 0.618

    # KIỂM TRA ĐIỀU KIỆN 1: Giá đi vào vùng đảo chiều tiềm năng Fibo (0.5 - 0.618) biên độ sai số 0.5%
    in_fibo_zone = False
    if (fibo_618 * 0.995) <= current_price <= (fibo_500 * 1.005):
        in_fibo_zone = True
        has_signal = True # Kích hoạt có tín hiệu

    # --- 3.2 Phân tích Dòng tiền Volume & Wyckoff Khung M30 ---
    avg_vol_m30 = df_m30['vol'].iloc[-21:-1].mean()
    last_vol_m30 = df_m30['vol'].iloc[-1]
    
    # KIỂM TRA ĐIỀU KIỆN 2: Volume đột biến gấp 1.8 lần trung bình (Dấu hiệu cá mập ra/vào hàng)
    vol_status = "Bình thường"
    if last_vol_m30 > avg_vol_m30 * 1.8:
        vol_status = "ĐỘT BIẾN MẠNH 🚨"
        has_signal = True # Kích hoạt có tín hiệu

    # Cấu trúc Wyckoff rút gọn
    last_close = df_m30['close'].iloc[-1]
    last_open = df_m30['open'].iloc[-1]
    spread = abs(last_close - last_open)
    total_range = df_m30['high'].iloc[-1] - df_m30['low'].iloc[-1]
    
    wyckoff_signal = "Hấp thụ cung cầu tích lũy"
    if last_vol_m30 > avg_vol_m30 * 1.3:
        if last_close > last_open and spread < total_range * 0.35:
            wyckoff_signal = "Effort vs Result (Nỗ lực tăng nhưng bị đè bán - Dấu hiệu phân phối/Hấp thụ Cung)"
            has_signal = True
        elif last_close > last_open:
            wyckoff_signal = "Sign of Strength (SOS - Lực cầu đẩy giá quyết liệt)"
            has_signal = True
        elif last_close < last_open:
            wyckoff_signal = "Sign of Weakness (SOW - Áp lực bán hoảng loạn)"
            has_signal = True

    # Gom báo cáo chi tiết của coin này lại
    coin_report = f"""
    + Đồng coin: {coin}
      - Giá hiện tại: {current_price} USDT
      - Trạng thái Fibo 4H: {'Đang nằm trong vùng Golden Pocket (0.5 - 0.618)🎯' if in_fibo_zone else 'Nằm ngoài vùng kháng cự/hỗ trợ Fibo lớn'}
      - Mốc Fibo tham chiếu: 0.382 ({fibo_382:.2f}) | 0.500 ({fibo_500:.2f}) | 0.618 ({fibo_618:.2f})
      - Khối lượng M30: {vol_status} (Hiện tại: {last_vol_m30:.1f} / TB 20p: {avg_vol_m30:.1f})
      - Tín hiệu cấu trúc Wyckoff: {wyckoff_signal}
    """
    return coin_report, has_signal

# ==========================================
# 4. GỌI GROQ AI TỔNG HỢP CHIẾN LƯỢC
# ==========================================
def ask_groq_ai(full_market_report):
    prompt = f"""
    Bạn là một hệ thống AI phân tích kỹ thuật tối cao chuyên sâu về Wyckoff (VSA) và Fibonacci.
    Dưới đây là báo cáo quét các đồng coin đang có DẤU HIỆU BIẾN ĐỘNG hoặc CHẠM CÁC VÙNG GIÁ QUAN TRỌNG:
    {full_market_report}

    Hãy xuất bản một bản tin "BÁO ĐỘNG KÈO GIAO DỊCH" gửi lên Telegram theo các tiêu chí sau:
    1. Tiêu đề nổi bật, báo rõ phát hiện cơ hội giao dịch.
    2. Chỉ ra chính xác đồng coin nào đang có tín hiệu đẹp nhất (Ví dụ: Chạm vùng Fibo cứng + Vol lớn đột biến đúng chuẩn Wyckoff).
    3. Đưa ra gợi ý kịch bản hành động cụ thể (Ví dụ: Chờ nến xác nhận để Long/Short hoặc tiếp tục quan sát mốc giá nào).
    
    Yêu cầu: Ngôn từ tiếng Việt đanh thép, súc tích, định dạng Markdown đẹp mắt với các icon (🔥, 🎯, 🚨, 📈, 📉), tuyệt đối không viết lý thuyết suông dài dòng.
    """
    try:
        completion = groq_client.chat.completions.create(
            model="llama3-8b-8192",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=800
        )
        return completion.choices[0].message.content
    except Exception as e:
        return f"Lỗi gọi API Groq: {e}"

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
    market_has_signal = False
    full_report = "=== BÁO CÁO TOÀN DIỆN THỊ TRƯỜNG BIẾN ĐỘNG ===\n"
    
    for coin in COINS:
        print(f"Đang quét {coin}...")
        df_m30 = get_okx_candles(coin, "30m", 60)
        df_h4 = get_okx_candles(coin, "4h", 60)
        
        coin_analysis, has_signal = analyze_coin_data(coin, df_m30, df_h4)
        
        if has_signal:
            market_has_signal = True
            full_report += coin_analysis
            print(f"-> Phát hiện tín hiệu có kèo tiềm năng trên {coin}!")
        else:
            print(f"-> {coin} đang đi ngang bình thường, bỏ qua.")

    # KIỂM TRA CHỐT: CHỈ KHI CÓ ÍT NHẤT 1 ĐỒNG COIN CÓ BIẾN ĐỘNG THÌ MỚI GỬI TELEGRAM
    if market_has_signal:
        print("\n[BIẾN ĐỘNG CHÚ Ý] Đang gửi dữ liệu sang Groq AI phân tích kèo...")
        ai_analysis_result = ask_groq_ai(full_report)
        send_telegram_message(ai_analysis_result)
        print("Đã bắn kèo về Telegram thành công!")
    else:
        print("\n[BÌNH YÊN] Thị trường không có tín hiệu đột biến nào. Kết thúc phiên quét an toàn.")
