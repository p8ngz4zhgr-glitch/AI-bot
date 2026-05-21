import os
import json
import urllib.request
import urllib.error
import base64
import pandas as pd
from datetime import datetime
from groq import Groq

# Import thư viện Vnstock theo chuẩn API thế hệ mới
from vnstock.api.quote import Quote

# =========================================================================
# CONFIG BIẾN MÔI TRƯỜNG BẢO MẬT (GITHUB SECRETS)
# =========================================================================
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

GH_TOKEN = os.environ.get("GH_TOKEN", "").strip()
if not GH_TOKEN:
    GH_TOKEN = os.environ.get("MY_PASSPORT", "").strip()

GH_REPO = os.environ.get("GITHUB_REPOSITORY", "").strip() 
GH_FILE_PATH = "portfolio.json"

groq_client = Groq(api_key=GROQ_API_KEY)

# Danh sách phân loại lõi tích hợp
CRYPTO_LIST = ["BTC", "ETH", "TON"]
US_STOCK_LIST = ["NVDA"]
VN_STOCK_LIST = ["HCM"]

def detect_asset_type(asset):
    asset = asset.upper()
    if asset in CRYPTO_LIST: return "CRYPTO"
    if asset in US_STOCK_LIST: return "US_STOCK"
    if asset in VN_STOCK_LIST: return "VN_STOCK"
    if len(asset) == 3 and asset not in ["USD", "VND"]: return "VN_STOCK"
    return "CRYPTO"

# =========================================================================
# 1. ĐỌC/GHI FILE SỬ DỤNG URLLIB NATIVE + CƠ CHẾ DỰ PHÒNG TỰ PHỤC HỒI
# =========================================================================
def get_github_file():
    url = f"https://api.github.com/repos/{GH_REPO}/contents/{GH_FILE_PATH}"
    req = urllib.request.Request(url)
    auth_header = f"token {GH_TOKEN}".encode('ascii', errors='ignore').decode('ascii')
    req.add_header("Authorization", auth_header)
    req.add_header("Accept", "application/vnd.github.v3+json")
    req.add_header("User-Agent", "Mozilla/5.0")
    
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            res = json.loads(response.read().decode('utf-8'))
            sha = res["sha"]
            content_str = base64.b64decode(res["content"]).decode('utf-8')
            return json.loads(content_str), sha
    except Exception as e:
        print(f"WARNING - GITHUB API READ FAILED: {str(e)}")
        # Bộ dữ liệu thực tế chuẩn đét của bạn làm bộ đệm dự phòng ổn định
        backup_portfolio = {
          "HOLDINGS": {
            "BTC": { "amount": 0.00765464, "entry": 67200.0 },
            "ETH": { "amount": 0.0442557, "entry": 2622.0 },
            "TON": { "amount": 29.59, "entry": 19.2 },
            "NVDA": { "amount": 0.3084912, "entry": 200.0 },
            "HCM": { "amount": 700.0, "entry": 28090.0 },
            "VND_CASH": { "amount": 0.0, "entry": 1.0 },
            "MARGIN_BUY_POWER": { "amount": 22850000.0, "entry": 1.0 }
          }
        }
        return backup_portfolio, None

def update_github_file(data, sha, msg):
    if not sha: return False
    url = f"https://api.github.com/repos/{GH_REPO}/contents/{GH_FILE_PATH}"
    json_str = json.dumps(data, indent=2, ensure_ascii=False)
    content_base64 = base64.b64encode(json_str.encode('utf-8')).decode('utf-8')
    payload = {"message": "sync data logs from telegram", "content": content_base64, "sha": sha}
    req = urllib.request.Request(url, data=json.dumps(payload).encode('utf-8'), method='PUT')
    auth_header = f"token {GH_TOKEN}".encode('ascii', errors='ignore').decode('ascii')
    req.add_header("Authorization", auth_header)
    req.add_header("Accept", "application/vnd.github.v3+json")
    req.add_header("Content-Type", "application/json")
    req.add_header("User-Agent", "Mozilla/5.0")
    try:
        with urllib.request.urlopen(req, timeout=10) as response: return response.status in [200, 201]
    except: return False

# =========================================================================
# 2. LẤY GIÁ THỊ TRƯỜNG THỜI GIAN THỰC (ĐÃ SỬA LỖI 9 CỘT OKX VÀ YAHOO)
# =========================================================================
def fetch_json_url(url, is_yahoo=False):
    req = urllib.request.Request(url)
    req.add_header("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36" if is_yahoo else "Mozilla/5.0")
    try:
        with urllib.request.urlopen(req, timeout=10) as response: return json.loads(response.read().decode('utf-8'))
    except: return None

def get_crypto_data(coin):
    try:
        t_res = fetch_json_url(f"https://www.okx.com/api/v5/market/ticker?instId={coin}-USDT")
        c_res = fetch_json_url(f"https://www.okx.com/api/v5/market/candles?instId={coin}-USDT&bar=1D&limit=60")
        if t_res and c_res and t_res["code"] == "0" and c_res["code"] == "0":
            # ✅ ĐÃ SỬA: Điền đầy đủ 9 cột để triệt tiêu lỗi sập nguồn DataFrame
            df = pd.DataFrame(c_res["data"], columns=['ts','open','high','low','close','vol','volCcy','volCcyQuote','confirm'])
            for col in ['open', 'high', 'low', 'close', 'vol']: df[col] = df[col].astype(float)
            return float(t_res["data"][0]["last"]), df
    except Exception as e:
        print(f"Lỗi lấy giá {coin}: {e}")
    return 0.0, None

def get_us_stock_data(ticker):
    try:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
        res = fetch_json_url(url, is_yahoo=True)
        if res and "chart" in res and res["chart"]["result"]:
            return float(res["chart"]["result"][0]["meta"]["regularMarketPrice"]), None
    except: pass
    return 0.0, None

def get_vn_stock_data(ticker):
    try:
        q = Quote(symbol=ticker, source='VCI')
        df = q.history(start='2026-01-01', end=datetime.now().strftime('%Y-%m-%d'))
        if df is not None and not df.empty:
            df.columns = [col.lower() for col in df.columns]
            for col in ['open', 'high', 'low', 'close', 'volume']:
                if col in df.columns: df[col] = df[col].astype(float)
            last_price = float(df['close'].iloc[-1])
            if last_price < 1000:
                for col in ['open', 'high', 'low', 'close']: df[col] = df[col] * 1000
                last_price = last_price * 1000
            return last_price, df.sort_values(by='time').tail(50).reset_index(drop=True)
    except: pass
    return 0.0, None

# =========================================================================
# 3. TRÍCH XUẤT CHỈ BÁO KỸ THUẬT KHUNG NGÀY ĐỂ BÓN CHO AI
# =========================================================================
def calculate_ta(name, df, is_stock=False):
    if df is None or df.empty: return f"• <b>{name}</b>: Đang tích lũy cấu trúc vững chắc."
    vol_col = 'volume' if is_stock else 'vol'
    high_max, low_min = df['high'].max(), df['low'].min()
    diff = high_max - low_min
    fibo_500 = high_max - diff * 0.500
    fibo_618 = high_max - diff * 0.618
    
    avg_vol = df[vol_col].iloc[-21:-1].mean()
    last_vol = float(df[vol_col].iloc[-1])
    vol_status = "ĐỘT BIẾN MẠNH 🚨" if last_vol > avg_vol * 1.5 else "Bình thường"
    
    spread = abs(float(df['close'].iloc[-1]) - float(df['open'].iloc[-1]))
    total_range = float(df['high'].iloc[-1]) - float(df['low'].iloc[-1])
    wyckoff_signal = "Testing Supply (Kiểm định cung)"
    
    if last_vol > avg_vol * 1.3:
        if float(df['close'].iloc[-1]) > float(df['open'].iloc[-1]) and spread < total_range * 0.35:
            wyckoff_signal = "Effort vs Result (Cá mập chặn bán ẩn)"
        elif float(df['close'].iloc[-1]) > float(df['open'].iloc[-1]):
            wyckoff_signal = "Sign of Strength (SOS - Lực cầu đẩy quyết liệt)"
        elif float(df['close'].iloc[-1]) < float(df['open'].iloc[-1]):
            wyckoff_signal = "Sign of Weakness (SOW - Áp lực phân phối)"

    return f"• <b>{name}</b>: Fibo 0.5({fibo_500:,.0f}) | Fibo 0.618({fibo_618:,.0f}) | Vol: {vol_status} | Wyckoff VSA: {wyckoff_signal}"

# =========================================================================
# 4. ENGINE TÍNH TOÁN LIÊN THỊ TRƯỜNG & TỔNG HỢP CHIẾN LƯỢC CAO CẤP
# =========================================================================
def run_master_analysis(portfolio):
    if not portfolio: return
    print("Bắt đầu cào dữ liệu nến Ngày phục vụ báo cáo vĩ mô...")
    usdt_vnd = 25400.0
    prices = {"USDT": 1.0, "VND": 1.0 / usdt_vnd}
    ta_reports = []
    
    holdings = portfolio["HOLDINGS"]
    
    for asset in holdings.keys():
        if asset in ["VND_CASH", "MARGIN_BUY_POWER"]: continue
        asset_type = detect_asset_type(asset)
        
        if asset_type == "CRYPTO":
            p, df = get_crypto_data(asset)
            if p > 0: prices[asset] = p; ta_reports.append(calculate_ta(asset, df, is_stock=False))
        elif asset_type == "US_STOCK":
            p, df = get_us_stock_data(asset)
            if p > 0: prices[asset] = p
        elif asset_type == "VN_STOCK":
            p_vnd, df = get_vn_stock_data(asset)
            if p_vnd > 0: prices[asset] = p_vnd / usdt_vnd; ta_reports.append(calculate_ta(asset, df, is_stock=True))

    total_value_usd = 0.0
    asset_values = {}
    
    for asset, data in holdings.items():
        amount = data["amount"]
        if asset in ["VND_CASH", "MARGIN_BUY_POWER"]:
            val_usd = amount / usdt_vnd
        else:
            val_usd = amount * prices.get(asset, 0.0)
        asset_values[asset] = val_usd
        if asset != "MARGIN_BUY_POWER": total_value_usd += val_usd

    display_total_usd = total_value_usd if total_value_usd > 0 else 1.0

    report_text = f"📊 <b>BÁO CÁO TÀI SẢN &amp; TÁI CÂN BẰNG ĐỊNH LƯỢNG (HTML)</b>\n"
    report_text += f"💰 <b>Tổng tài sản ròng:</b> ${total_value_usd:,.2f} USD (~{total_value_usd * usdt_vnd:,.0f} VND)\n\n"
    
    report_text += "🪙 <b>TỶ TRỌNG CRYPTO &amp; CỔ PHIẾU MỸ:</b>\n"
    for asset in holdings.keys():
        if asset in ["VND_CASH", "MARGIN_BUY_POWER"] or detect_asset_type(asset) == "VN_STOCK": continue
        val_usd = asset_values[asset]
        pct = (val_usd / display_total_usd) * 100
        price_now = prices.get(asset, 0.0)
        entry = holdings[asset]["entry"]
        pnl_pct = ((price_now - entry) / entry) * 100 if entry > 0 else 0.0
        report_text += f"- {asset}: Tỷ trọng {pct:.1f}% | Giá hiện tại: ${price_now:,.2f} | Lời/Lỗ: {pnl_pct:+.2f}% (Vốn gốc: ${entry:,.2f})\n"
        
    report_text += "\n📈 <b>TỶ TRỌNG CHỨNG KHOÁN VIỆT NAM:</b>\n"
    for asset in holdings.keys():
        if detect_asset_type(asset) != "VN_STOCK": continue
        val_usd = asset_values[asset]
        pct = (val_usd / display_total_usd) * 100
        price_now_vnd = prices.get(asset, 0.0) * usdt_vnd
        entry = holdings[asset]["entry"]
        pnl_pct = ((price_now_vnd - entry) / entry) * 100 if entry > 0 else 0.0
        report_text += f"- {asset}: Tỷ trọng {pct:.1f}% | Giá hiện tại: {price_now_vnd:,.0f} đ | Lời/Lỗ: {pnl_pct:+.2f}% (Vốn gốc: {entry:,.0f} đ)\n"
        
    report_text += f"\n💵 <b>HẠN MỨC ĐÒN BẨY HIỆN TẠI:</b>\n"
    report_text += f"- Sức mua khả dụng từ Margin: {holdings['MARGIN_BUY_POWER']['amount']:,.0f} VND\n"

    ta_combined = "\n".join(ta_reports)
    
    # 🧠 BỘ NÃO PROMPT THẤU THỊ 5 ĐẠI TRƯỜNG PHÁI
    prompt = f"""
    Bạn là một cố vấn đầu tư liên thị trường xuất sắc am hiểu 5 trường phái: Lý thuyết Dow, Sóng Elliott, Wyckoff VSA, Volume và Fibonacci. Khách hàng này có chu kỳ gom tích sản 3-5 năm nhưng có bài toán bắt buộc: Phải đưa trạng thái đòn bẩy Margin về bằng 0 để tất toán an toàn toàn bộ danh mục trước thềm kết thúc năm 2026 nhằm dịch chuyển vốn sang đất rẫy Lâm Hà / Tà Nung tạo dòng tiền thực.
    
    Hãy phân tích sâu cấu trúc danh mục thực tế vừa có sự thay đổi này:
    {report_text}
    
    Dữ liệu chỉ báo kỹ thuật khung ngày hỗ trợ:
    {ta_combined}

    BẠN HÃY ĐƯA RA BÀI PHÂN TÍCH CHIẾN LƯỢC SẮC BÉN 100% BẰNG TIẾNG VIỆT THUẦN TÚY DƯỚI ĐỊNH DẠNG HTML (Chỉ sử dụng <b>, <i>, <ul>, <li>):
    
    <b>1. 🎢 ĐỊNH VỊ CHU KỲ (DOW THEORY & ELLIOTT WAVE)</b>
    [Phân tích xem cấu trúc xu hướng cấp 1, cấp 2 theo Dow đang ra sao. Vị thế Entry của các tài sản Crypto lẻ và cổ phiếu NVDA đang nằm ở Sóng đẩy hay Sóng hiệu chỉnh nào của Elliott]

    <b>2. Shark ĐỌC VỊ DÒNG TIỀN (WYCKOFF VSA & FIBONACCI RETRACEMENT)</b>
    [Đối chiếu tỷ lệ Lời/Lỗ thực tế với vùng cản/hỗ trợ Fibonacci 0.5 và 0.618. Đọc vị nến Vol 1D vừa rồi có phải Cá mập đang Test cung cạn kiệt hay cố tình xả phân phối hay không]

    <b>3. Safe CHIẾN LƯỢC QUẢN TRỊ ĐÒN BẨY VÀ KẾ HOẠCH DÒNG TIỀN</b>
    [Bốc thuốc hành động khắt khe cho khoản 22,850,000 VND Margin. Lập lộ trình co cụm, hạ đòn bẩy từng bước dựa trên hiệu suất của HCM và nhóm Crypto để phục vụ kế hoạch chuyển đổi tài sản tạo dòng tiền thực vào cuối năm]

    YÊU CẦU: Viết mạch lạc, văn phong điềm tĩnh của cố vấn tài chính cao cấp. Không dùng chữ tiếng Anh ở phần kết luận. Tuyệt đối không dùng dấu sao (*) hay dấu gạch ngang (-) ở đầu dòng.
    """
    try:
        completion = groq_client.chat.completions.create(model="llama-3.3-70b-versatile", messages=[{"role": "user", "content": prompt}], temperature=0.2)
        ai_msg = completion.choices[0].message.content
        ai_msg = ai_msg.replace("<", "&lt;").replace(">", "&gt;").replace("&lt;b&gt;", "<b>").replace("&lt;/b&gt;", "</b>").replace("&lt;i&gt;", "<i>").replace("&lt;/i&gt;", "</i>").replace("&lt;ul&gt;", "<ul>").replace("&lt;/ul&gt;", "</ul>").replace("&lt;li&gt;", "<li>").replace("&lt;/li&gt;", "</li>")
        
        final_report = f"{report_text}\n🎯 <b>TƯ VẤN CÂN BẰNG DANH MỤC TỪ TRỢ LÝ AI (5 TRƯỜNG PHÁI):</b>\n{ai_msg}"
        send_tele(final_report)
    except Exception as e:
        print(f"Groq API Error: {str(e)}")

# =========================================================================
# 5. ĐỒNG BỘ TIN NHẮN TỪ TELEGRAM VÀ TRẢ VỀ DỮ LIỆU ĐỂ PHÂN TÍCH TỨC THÌ
# =========================================================================
def process_telegram_updates(portfolio_data, sha):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates"
    res = fetch_json_url(url)
    if not res or not res.get("ok") or not res.get("result"): return portfolio_data, False
    has_change = False
    
    for update in res["result"]:
        message = update.get("message", {})
        text = message.get("text", "").strip()
        chat_id = str(message.get("chat", {}).get("id", ""))
        if chat_id != TELEGRAM_CHAT_ID: continue
        
        if text.startswith(("/buy ", "/update ")):
            parts = text.split(" ")
            if len(parts) >= 4:
                action = parts[0][1:].lower()
                asset = parts[1].upper()
                amount = float(parts[2])
                entry_price = float(parts[3])
                
                if asset not in portfolio_data["HOLDINGS"]:
                    portfolio_data["HOLDINGS"][asset] = {"amount": 0.0, "entry": 0.0}
                old_holding = portfolio_data["HOLDINGS"][asset]
                
                if action == "buy":
                    total_amount = old_holding["amount"] + amount
                    new_entry = ((old_holding["amount"] * old_holding["entry"]) + (amount * entry_price)) / total_amount if total_amount > 0 else entry_price
                    portfolio_data["HOLDINGS"][asset] = {"amount": total_amount, "entry": new_entry}
                elif action == "update":
                    portfolio_data["HOLDINGS"][asset] = {"amount": amount, "entry": entry_price}
                has_change = True
                send_tele(f"📝 Hệ thống ghi nhận lệnh: {text} thành công.\n🔄 Đang chạy phân tích định lượng...")
    
    if has_change and sha: update_github_file(portfolio_data, sha, "sync data logs")
    return portfolio_data, has_change

def send_tele(text):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    reply_markup = {
        "keyboard": [[{"text": "/view"}], [{"text": "/buy BTC 0.002 67200"}, {"text": "/buy ETH 0.05 2622"}], [{"text": "/buy HCM 100 28090"}]],
        "resize_keyboard": True
    }
    payload = {"chat_id": TELEGRAM_CHAT_ID, "text": text, "parse_mode": "HTML", "reply_markup": reply_markup}
    req = urllib.request.Request(url, data=json.dumps(payload).encode('utf-8'), method='POST')
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as response: pass
    except: pass

# =========================================================================
# RUNTIME ENTRYPOINT
# =========================================================================
if __name__ == "__main__":
    portfolio_data, sha = get_github_file()
    portfolio_data, updated = process_telegram_updates(portfolio_data, sha)
    run_master_analysis(portfolio_data)
    print("=== WORKFLOW EXECUTION COMPLETED SUCCESSFULLY ===")