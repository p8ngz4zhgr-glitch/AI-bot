import os
import requests
import pandas as pd
import numpy as np
from groq import Groq

# Cấu hình API từ Secrets
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

groq_client = Groq(api_key=GROQ_API_KEY)
COINS = ["BTC-USDT", "ETH-USDT"]

def get_okx_candles(inst_id, bar="1D", limit=150):
    url = f"https://www.okx.com/api/v5/market/candles?instId={inst_id}&bar={bar}&limit={limit}"
    try:
        response = requests.get(url, timeout=15)
        data = response.json()
        if data.get("code") == "0":
            df = pd.DataFrame(data["data"], columns=['ts', 'open', 'high', 'low', 'close', 'vol', 'volCcy', 'confirm'])
            for col in ['open', 'high', 'low', 'close', 'vol']:
                df[col] = df[col].astype(float)
            return df.iloc[::-1].reset_index(drop=True)
    except Exception as e:
        print(f"Lỗi lấy dữ liệu {inst_id} ({bar}): {e}")
    return None

def calculate_indicators(df):
    if df is None or len(df) < 100: return {}
    
    # 1. Tính toán các đường MA trung và dài hạn
    df['MA20'] = df['close'].rolling(window=20).mean()
    df['MA50'] = df['close'].rolling(window=50).mean()
    df['MA200'] = df['close'].rolling(window=120).mean() # Dùng 120 thay cho 200 nếu giới hạn nến OKX hẹp
    
    current_price = df['close'].iloc[-1]
    high_max = df['high'].max()
    low_min = df['low'].min()
    diff = high_max - low_min
    
    # 2. Tính Fibonacci Retracement vĩ mô
    fibo = {
        "0.382": high_max - diff * 0.382,
        "0.500": high_max - diff * 0.500,
        "0.618": high_max - diff * 0.618,
        "0.786": high_max - diff * 0.786
    }
    
    # 3. Phân tích Lý thuyết Dow (Đỉnh/Đáy cấu trúc gần nhất)
    # Tìm đỉnh đáy danh nghĩa trong 20 phiên gần đây
    recent_df = df.iloc[-20:]
    recent_high = recent_df['high'].max()
    recent_low = recent_df['low'].min()
    
    # 4. Phân tích Dòng tiền Volume phiên đóng nến D
    avg_vol = df['vol'].iloc[-30:-1].mean()
    last_vol = df['vol'].iloc[-1]
    vol_ratio = last_vol / avg_vol

    return {
        "current_price": current_price,
        "ma20": df['MA20'].iloc[-1],
        "ma50": df['MA50'].iloc[-1],
        "ma200": df['MA200'].iloc[-1],
        "fibo": fibo,
        "recent_high": recent_high,
        "recent_low": recent_low,
        "vol_ratio": vol_ratio,
        "last_close": df['close'].iloc[-1],
        "last_open": df['open'].iloc[-1],
        "last_high": df['high'].iloc[-1],
        "last_low": df['low'].iloc[-1]
    }

def generate_master_prompt(btc_data, eth_data):
    return f"""
    Bạn là một nhà phân tích trưởng quỹ đầu tư Crypto, bậc thầy về các lý thuyết:
    - Lý thuyết Dow & Sóng Elliott (Cấu trúc xu hướng và các pha sóng).
    - Phương pháp Wyckoff / VSA (Phân tích mối quan hệ giữa Giá và Khối lượng).
    - Tỷ lệ Fibonacci và các đường trung bình động (MA20, MA50, MA200).

    Dưới đây là thông số kỹ thuật cứng vừa đóng nến Ngày (D) của BTC và ETH:
    
    [DỮ LIỆU BTC]:
    - Giá hiện tại: {btc_data['current_price']} USDT (Nến D: Cao nhất {btc_data['last_high']}, Thấp nhất {btc_data['last_low']})
    - Kháng cự/Đáy Dow (20 phiên): Đỉnh {btc_data['recent_high']} | Đáy {btc_data['recent_low']}
    - Đường chỉ báo: MA20={btc_data['ma20']:.1f}, MA50={btc_data['ma50']:.1f}, MA200={btc_data['ma200']:.1f}
    - Các mốc Fibonacci vĩ mô: 0.382({btc_data['fibo']['0.382']:.1f}) | 0.500({btc_data['fibo']['0.500']:.1f}) | 0.618({btc_data['fibo']['0.618']:.1f})
    - Tỷ lệ Volume D so với trung bình 30 ngày: {btc_data['vol_ratio']:.2f} lần.

    [DỮ LIỆU ETH]:
    - Giá hiện tại: {eth_data['current_price']} USDT (Nến D: Cao nhất {eth_data['last_high']}, Thấp nhất {eth_data['last_low']})
    - Kháng cự/Đáy Dow (20 phiên): Đỉnh {eth_data['recent_high']} | Đáy {eth_data['recent_low']}
    - Đường chỉ báo: MA20={eth_data['ma20']:.1f}, MA50={eth_data['ma50']:.1f}, MA200={eth_data['ma200']:.1f}
    - Các mốc Fibonacci vĩ mô: 0.382({eth_data['fibo']['0.382']:.1f}) | 0.500({eth_data['fibo']['0.500']:.1f}) | 0.618({eth_data['fibo']['0.618']:.1f})
    - Tỷ lệ Volume D so với trung bình 30 ngày: {eth_data['vol_ratio']:.2f} lần.

    HÃY VIẾT BẢN TIN NHẬN ĐỊNH THỊ TRƯỜNG BUỔI SÁNG (Gửi Telegram lúc 7:01):
    1. 【TỔNG QUAN XU HƯỚNG DOW & MA】: Giá đang nằm trên hay dưới các đường MA? Cấu trúc Đỉnh/Đáy của lý thuyết Dow đang là Tăng, Giảm hay Chợ Vỡ (Sideway)?
    2. 【GÓC NHÌN SÓNG ELLIOTT & FIBONACCI】: Đánh giá vị trí giá hiện tại đang có khả năng thuộc sóng tăng/điều chỉnh nào, đang phản ứng tốt tại mốc Fibo nào?
    3. 【PHÂN TÍCH KHỐI LƯỢNG WYCKOFF & DÒNG TIỀN】: Phiên đóng nến hôm qua với Volume như vậy thể hiện hành vi gì của Big Boy (Gom hàng - Accumulation, Phân phối - Distribution, hay Kiệt quệ lực bán/mua)?
    4. 【KỊCH BẢN CHIẾN LƯỢC TRONG NGÀY】: Các mốc hỗ trợ/kháng cự cốt tử cần quan sát và lời khuyên hành động giao dịch cho ngày hôm nay.

    Yêu cầu: Viết hoàn toàn bằng tiếng Việt chuyên nghiệp, bố cục phân tách rõ ràng bằng các đường kẻ hoặc tiêu đề đậm, sử dụng emoji tinh tế, tập trung sâu vào tính logic của các lý thuyết phối hợp với nhau.
    """

def ask_groq(prompt):
    try:
        completion = groq_client.chat.completions.create(
            model="llama3-8b-8192", # Bạn có thể đổi sang bản 70b nếu muốn phân tích sâu sắc hơn nữa
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=1500
        )
        return completion.choices[0].message.content
    except Exception as e:
        return f"Lỗi hệ thống Groq AI: {e}"

def send_telegram(text):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    requests.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": text, "parse_mode": "Markdown"}, timeout=15)

if __name__ == "__main__":
    print("Bắt đầu cào dữ liệu nến Ngày phục vụ báo cáo vĩ mô...")
    btc_candles = get_okx_candles("BTC-USDT", "1D", 150)
    eth_candles = get_okx_candles("ETH-USDT", "1D", 150)
    
    btc_data = calculate_indicators(btc_candles)
    eth_data = calculate_indicators(eth_candles)
    
    if btc_data and eth_data:
        print("Đang tổng hợp dữ liệu kỹ thuật cứng và đẩy qua Groq AI...")
        master_prompt = generate_master_prompt(btc_data, eth_data)
        ai_report = ask_groq(master_prompt)
        
        print("Gửi bản tin sáng 7:01 về Telegram...")
        send_telegram(ai_report)
        print("Hoàn thành báo cáo sáng!")
    else:
        print("Lỗi phân tích chỉ số do thiếu dữ liệu đầu vào.")
