import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import json
from datetime import datetime

st.set_page_config(page_title="iPro Wealth", page_icon="📈", layout="wide")

st.markdown("""
<style>
    .block-container { padding-top: 1rem; padding-bottom: 2rem; max-width: 900px; }
    .stButton>button { width: 100%; border-radius: 8px; font-weight: bold; }
    .card {
        background-color: #161b22;
        border: 1px solid #30363d;
        border-radius: 10px;
        padding: 15px;
        margin-bottom: 12px;
        color: #f0f6fc;
    }
    .badge-hold { background-color: #1f6feb; color: white; padding: 3px 10px; border-radius: 12px; font-size: 12px; font-weight: bold; }
    .badge-buy { background-color: #238636; color: white; padding: 3px 10px; border-radius: 12px; font-size: 12px; font-weight: bold; }
    .badge-sell { background-color: #da3633; color: white; padding: 3px 10px; border-radius: 12px; font-size: 12px; font-weight: bold; }
    .badge-wait { background-color: #9e6a03; color: white; padding: 3px 10px; border-radius: 12px; font-size: 12px; font-weight: bold; }
</style>
""", unsafe_allow_html=True)

APP_PIN = "1234"
query_params = st.query_params

if "authenticated" not in st.session_state:
    st.session_state.authenticated = (query_params.get("auth") == APP_PIN)

if not st.session_state.authenticated:
    st.markdown("### 🔐 iPro Wealth - પ્રાઇવેટ લોગિન")
    pin_input = st.text_input("તમારો 4-ડિજિટ PIN નાખો:", type="password", max_chars=4)
    if st.button("Unlock App"):
        if pin_input == APP_PIN:
            st.session_state.authenticated = True
            st.query_params["auth"] = APP_PIN
            st.rerun()
        else:
            st.error("❌ ખોટો PIN! ફરી પ્રયત્ન કરો.")
    st.stop()

if "portfolio" not in st.session_state:
    st.session_state.portfolio = []
if "watchlist" not in st.session_state:
    st.session_state.watchlist = []

@st.cache_data(ttl=3600)
def analyze_stock(symbol_input, buy_price=None):
    clean_sym = symbol_input.strip().upper()
    ticker_sym = clean_sym if (clean_sym.endswith(".NS") or clean_sym.endswith(".BO")) else f"{clean_sym}.NS"

    try:
        stock = yf.Ticker(ticker_sym)
        hist = stock.history(period="2y")
        if hist.empty and ticker_sym.endswith(".NS"):
            ticker_sym = f"{clean_sym}.BO"
            stock = yf.Ticker(ticker_sym)
            hist = stock.history(period="2y")

        if hist.empty:
            return None

        info = stock.info or {}
        news = stock.news[:4] if hasattr(stock, "news") and stock.news else []

        curr_price = round(float(hist["Close"].iloc[-1]), 2)
        prev_close = round(float(hist["Close"].iloc[-2]), 2) if len(hist) > 1 else curr_price
        day_chg = round(((curr_price - prev_close) / prev_close) * 100, 2)

        ema_20 = hist["Close"].ewm(span=20, adjust=False).mean().iloc[-1]
        ema_50 = hist["Close"].ewm(span=50, adjust=False).mean().iloc[-1]
        ema_200 = hist["Close"].ewm(span=200, adjust=False).mean().iloc[-1]

        delta = hist["Close"].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
        rs = gain / loss
        rsi_14 = round(float(100 - (100 / (1 + rs.iloc[-1]))), 1) if not pd.isna(rs.iloc[-1]) else 50.0

        high_6m = round(float(hist["High"].tail(126).max()), 2)
        drop_from_high = round(((high_6m - curr_price) / high_6m) * 100, 1)

        avg_vol_20 = hist["Volume"].tail(20).mean()
        recent_vol_5 = hist["Volume"].tail(5).mean()
        high_selling_vol = (curr_price < prev_close) and (recent_vol_5 > avg_vol_20 * 1.6)

        rev_growth = info.get("revenueGrowth", 0) or 0
        earn_growth = info.get("earningsGrowth", 0) or 0
        inst_hold = info.get("heldPercentInstitutions", 0) or 0
        insider_hold = info.get("heldPercentInsiders", 0) or 0
        debt_to_eq = info.get("debtToEquity", 0) or 0
        sector = info.get("sector", "N/A")
        comp_name = info.get("shortName", clean_sym)

        score = 50
        reasons_good = []
        reasons_bad = []

        if curr_price > ema_200:
            score += 15
            reasons_good.append("લાંબા ગાળાના ટ્રેન્ડ (200 EMA) થી ઉપર મજબૂત")
        else:
            score -= 15
            reasons_bad.append("200 EMA સપોર્ટની નીચે ટ્રેડ થઈ રહ્યો છે")

        if rev_growth > 0.05 or earn_growth > 0.05:
            score += 15
            reasons_good.append(f"કંપનીનો નફો/વેચાણ વધી રહ્યું છે ({round(max(rev_growth, earn_growth)*100, 1)}%)")
        elif earn_growth < -0.15:
            score -= 15
            reasons_bad.append("કંપનીના નફામાં ઘટાડો નોંધાયો છે")

        if (inst_hold + insider_hold) > 0.35:
            score += 10
            reasons_good.append(f"પ્રમોટર્સ અને મોટા રોકાણકારોનું હોલ્ડિંગ મજબૂત ({round((inst_hold+insider_hold)*100, 1)}%)")

        if 0 < debt_to_eq < 100:
            score += 5
            reasons_good.append("દેવું નિયંત્રણમાં છે")
        elif debt_to_eq > 200:
            score -= 10
            reasons_bad.append("કંપની પર દેવાનું પ્રમાણ વધારે છે")

        if high_selling_vol:
            score -= 15
            reasons_bad.append("મોટા વોલ્યુમ સાથે વેચવાલીના સંકેત")

        score = max(0, min(100, score))

        if score < 50 or curr_price < ema_200:
            watch_status = "🔴 નબળી પોઝિશન (AVOID NOW)"
            watch_badge = "badge-sell"
            watch_plan = f"હમણાં ન લેવો. શેર 200 EMA (₹{round(ema_200,2)}) ની નીચે નબળો છે. ₹{round(ema_200*1.02,2)} ઉપર મજબૂત થાય ત્યાં સુધી રાહ જુઓ."
        elif rsi_14 > 72 or curr_price > (ema_50 * 1.18):
            watch_status = "🟡 મોંઘો / ઓવરબોટ (WAIT FOR DIP)"
            watch_badge = "badge-wait"
            watch_plan = f"કંપની મજબૂત છે પણ ભાવ અત્યારે ખૂબ વધી ગયો છે (RSI: {rsi_14}). ઘટીને ₹{round(ema_20,2)} થી ₹{round(ema_50,2)} પાસે આવે ત્યારે ખરીદવો."
        elif drop_from_high >= 10 and curr_price >= ema_200:
            watch_status = "🔵 સપોર્ટ પર પુલબેક (GOOD DIP ENTRY)"
            watch_badge = "badge-buy"
            watch_plan = f"શેર ટોપ (₹{high_6m}) થી {drop_from_high}% ઘટીને મજબૂત સપોર્ટ પાસે છે. લાંબા ગાળા માટે અહીંથી ખરીદી શકાય."
        else:
            watch_status = "🟢 પરફેક્ટ પોઝિશન (BUY NOW)"
            watch_badge = "badge-buy"
            watch_plan = "શેર તેજીમાં છે, નફો અને મોટા રોકાણકારો મજબૂત છે, અને ભાવ પણ યોગ્ય લેવલ પર છે. અત્યારે એન્ટ્રી લઈ શકાય."

        pnl_pct = round(((curr_price - buy_price) / buy_price) * 100, 2) if (buy_price and buy_price > 0) else 0.0

        if score < 40 and (curr_price < ema_200) and (high_selling_vol or earn_growth < -0.15):
            signal, badge = "SELL ALERT", "badge-sell"
            advice = "🔴 ચેતવણી: કંપનીના પરિણામ/ટ્રેન્ડ નબળા પડ્યા છે અને મોટી વેચવાલી દેખાય છે."
        elif buy_price and pnl_pct < -18 and curr_price < ema_200:
            signal, badge = "SELL ALERT", "badge-sell"
            advice = "🔴 સુરક્ષા એલર્ટ: શેર તમારા ખરીદ ભાવથી 18%+ નીચે અને 200 EMA તોડી ચૂક્યો છે."
        elif score >= 65 and curr_price > ema_50:
            signal, badge = "STRONG BUY / HOLD", "badge-buy"
            advice = "🟢 મજબૂત સ્થિતિ: નફો, મોટા રોકાણકારો અને ટ્રેન્ડ બધું પોઝિટિવ છે."
        else:
            signal, badge = "SILENT HOLD", "badge-hold"
            advice = "🟡 શાંતિથી HOLD રાખો: સામાન્ય ઉતાર-ચઢાવ છે, પણ કંપની અને મોટા રોકાણકારો મજબૂત છે."

        return {
            "symbol": clean_sym, "name": comp_name, "sector": sector,
            "price": curr_price, "day_chg": day_chg,
            "ema_20": round(ema_20, 2), "ema_50": round(ema_50, 2), "ema_200": round(ema_200, 2),
            "rsi_14": rsi_14, "high_6m": high_6m, "drop_from_high": drop_from_high,
            "score": score, "signal": signal, "badge": badge, "advice": advice,
            "watch_status": watch_status, "watch_badge": watch_badge, "watch_plan": watch_plan,
            "pnl_pct": pnl_pct, "inst_hold": round(inst_hold * 100, 1),
            "insider_hold": round(insider_hold * 100, 1), "earn_growth": round(earn_growth * 100, 1),
            "good": reasons_good, "bad": reasons_bad, "news": news
        }
    except Exception:
        return None
      SCANNER_STOCKS = [
    "NHPC", "SJVN", "IRFC", "SUZLON", "RPOWER", "YESBANK", "IDFCFIRSTB", "UCOBANK", "MAHABANK", "NBCC",
    "BEL", "HAL", "TRENT", "DIXON", "POLYCAB", "PERSISTENT", "COFORGE", "KPITTECH", "TATAPOWER", "CDSL",
    "ANGELONE", "MCX", "BSE", "IREDA", "HUDCO", "RVNL", "MAZDOCK", "COCHINSHIP", "SOLARINDS", "TIINDIA",
    "RELIANCE", "TCS", "HDFCBANK", "ICICIBANK", "INFY", "SBIN", "BHARTIARTL", "LT", "ITC", "SUNPHARMA",
    "TATAMOTORS", "M&M", "BAJFINANCE", "TITAN", "ADANIPORTS", "NTPC", "POWERGRID", "COALINDIA", "ONGC", "ZOMATO"
]

st.title("📈 iPro Wealth (Auto-Pilot)")
st.caption(f"લાંબા ગાળાનું સ્માર્ટ રોકાણ • છેલ્લું અપડેટ: {datetime.now().strftime('%d-%b-%Y %I:%M %p')}")

tab1, tab2, tab3, tab4 = st.tabs(["💼 મારો પોર્ટફોલિયો", "👁️ મારું વોચલિસ્ટ", "🚀 Top BUY શેર", "🔍 શેર ચેક કરો"])

with tab1:
    st.subheader("તમારા ખરીદેલા શેરો (Auto-Pilot મોનિટરિંગ)")
    with st.expander("➕ નવો ખરીદેલો શેર ઉમેરો", expanded=(len(st.session_state.portfolio) == 0)):
        c1, c2, c3 = st.columns([2, 1.5, 1.5])
        new_sym = c1.text_input("શેરનું નામ", key="add_sym")
        new_price = c2.number_input("ખરીદ ભાવ (₹)", min_value=0.05, step=1.0, format="%.2f", key="add_price")
        new_qty = c3.number_input("ક્વોન્ટિટી", min_value=1, step=1, value=10, key="add_qty")

        if st.button("✅ પોર્ટફોલિયોમાં સેવ કરો"):
            if new_sym.strip():
                st.session_state.portfolio.append({
                    "symbol": new_sym.strip().upper(),
                    "buy_price": float(new_price),
                    "qty": int(new_qty),
                    "date": datetime.now().strftime("%d-%b-%Y")
                })
                st.success(f"{new_sym.upper()} સેવ થઈ ગયો!")
                st.rerun()

    if not st.session_state.portfolio:
        st.info("તમારા પોર્ટફોલિયોમાં હજુ કોઈ શેર નથી.")
    else:
        total_inv, total_curr, sell_alerts_count = 0.0, 0.0, 0
        for idx, item in enumerate(st.session_state.portfolio):
            data = analyze_stock(item["symbol"], item["buy_price"])
            if data:
                inv_val = item["buy_price"] * item["qty"]
                curr_val = data["price"] * item["qty"]
                pnl_rs = round(curr_val - inv_val, 2)
                total_inv += inv_val
                total_curr += curr_val
                if "SELL" in data["signal"]:
                    sell_alerts_count += 1
                pnl_color = "#3fb950" if pnl_rs >= 0 else "#f85149"

                st.markdown(f"""
                <div class="card">
                    <div style="display:flex; justify-content:space-between; align-items:center;">
                        <div><b style="font-size:18px;">{data['symbol']}</b> <span style="color:#8b949e;">({data['name']})</span></div>
                        <span class="{data['badge']}">{data['signal']}</span>
                    </div>
                    <hr style="border-color:#30363d; margin:8px 0;">
                    <div style="display:flex; justify-content:space-between; font-size:14px;">
                        <span>ખરીદ ભાવ: <b>₹{item['buy_price']}</b> ({item['qty']} શેર)</span>
                        <span>હાલનો ભાવ: <b>₹{data['price']}</b></span>
                        <span style="color:{pnl_color};">નફો/ખોટ: <b>₹{pnl_rs} ({data['pnl_pct']}%)</b></span>
                    </div>
                    <p style="margin-top:10px; margin-bottom:4px; font-size:14px;">{data['advice']}</p>
                    <small style="color:#8b949e;">સ્કોર: {data['score']}/100 | મોટા રોકાણકારો: {round(data['inst_hold']+data['insider_hold'],1)}% | નફાનો ગ્રોથ: {data['earn_growth']}%</small>
                </div>
                """, unsafe_allow_html=True)

                if st.button(f"🗑️ {item['symbol']} લિસ્ટમાંથી કાઢો", key=f"del_p_{idx}"):
                    st.session_state.portfolio.pop(idx)
                    st.rerun()

        st.divider()
        m1, m2, m3 = st.columns(3)
        m1.metric("કુલ રોકાણ", f"₹{round(total_inv, 2)}")
        m2.metric("હાલની કિંમત", f"₹{round(total_curr, 2)}", f"{round(total_curr - total_inv, 2)} ₹")
        m3.metric("🔴 SELL એલર્ટ", f"{sell_alerts_count} શેર")

    with st.expander("💾 Backup / Restore (પોર્ટફોલિયો અને વોચલિસ્ટ સુરક્ષિત રાખો)"):
        backup_data = {"portfolio": st.session_state.portfolio, "watchlist": st.session_state.watchlist}
        st.download_button("⬇️ આખો ડેટા ડાઉનલોડ કરો (Backup)", data=json.dumps(backup_data, indent=2), file_name="ipro_wealth_backup.json", mime="application/json")
        uploaded_file = st.file_uploader("⬆️ જૂની Backup ફાઈલ અપલોડ કરો", type=["json"])
        if uploaded_file is not None:
            loaded = json.load(uploaded_file)
            if isinstance(loaded, dict):
                st.session_state.portfolio = loaded.get("portfolio", [])
                st.session_state.watchlist = loaded.get("watchlist", [])
            elif isinstance(loaded, list):
                st.session_state.portfolio = loaded
            st.success("તમારો ડેટા પાછો આવી ગયો છે!")
            st.rerun()

with tab2:
    st.subheader("👁️ મારું વોચલિસ્ટ (કઈ પોઝિશનમાં છે અને ક્યારે લેવો?)")
    with st.expander("➕ વોચલિસ્ટમાં નવો શેર ઉમેરો", expanded=(len(st.session_state.watchlist) == 0)):
        w1, w2 = st.columns([2, 2])
        w_sym = w1.text_input("શેરનું નામ (દા.ત. CUPID, BSE, IRFC)", key="w_sym")
        w_note = w2.text_input("તમારી નોંધ (વૈકલ્પિક)", key="w_note")

        if st.button("👁️ વોચલિસ્ટમાં સેવ કરો"):
            if w_sym.strip():
                st.session_state.watchlist.append({"symbol": w_sym.strip().upper(), "note": w_note.strip()})
                st.success(f"{w_sym.upper()} વોચલિસ્ટમાં ઉમેરાઈ ગયો!")
                st.rerun()

    if not st.session_state.watchlist:
        st.info("તમારા વોચલિસ્ટમાં હજુ કોઈ શેર નથી.")
    else:
        for idx, w_item in enumerate(st.session_state.watchlist):
            w_data = analyze_stock(w_item["symbol"])
            if w_data:
                note_html = f"<br><small style='color:#d2a8ff;'>📝 તમારી નોંધ: {w_item['note']}</small>" if w_item.get("note") else ""
                st.markdown(f"""
                <div class="card">
                    <div style="display:flex; justify-content:space-between; align-items:center;">
                        <div><b style="font-size:18px;">{w_data['symbol']}</b> <span style="color:#8b949e;">({w_data['name']})</span></div>
                        <span class="{w_data['watch_badge']}">{w_data['watch_status']}</span>
                    </div>
                    <hr style="border-color:#30363d; margin:8px 0;">
                    <div style="display:flex; justify-content:space-between; font-size:14px;">
                        <span>હાલનો ભાવ: <b>₹{w_data['price']}</b> ({w_data['day_chg']}%)</span>
                        <span>સ્માર્ટ સ્કોર: <b>{w_data['score']}/100</b></span>
                        <span>સપોર્ટ: <b>₹{w_data['ema_50']} - ₹{w_data['ema_200']}</b></span>
                    </div>
                    <p style="margin-top:10px; margin-bottom:4px; font-size:14px; color:#e6edf3;"><b>📌 ક્યારે લેવો:</b> {w_data['watch_plan']}</p>
                    <small style="color:#8b949e;">6M હાઈ: ₹{w_data['high_6m']} ({w_data['drop_from_high']}% નીચે) | RSI: {w_data['rsi_14']}</small>
                    {note_html}
                </div>
                """, unsafe_allow_html=True)

                b1, b2 = st.columns(2)
                if b1.button("💼 ખરીદ્યો (પોર્ટફોલિયોમાં મૂકો)", key=f"move_w_{idx}"):
                    st.session_state.portfolio.append({"symbol": w_data["symbol"], "buy_price": w_data["price"], "qty": 1, "date": datetime.now().strftime("%d-%b-%Y")})
                    st.session_state.watchlist.pop(idx)
                    st.rerun()
                if b2.button("🗑️ કાઢો", key=f"del_w_{idx}"):
                    st.session_state.watchlist.pop(idx)
                    st.rerun()

with tab3:
    st.subheader("🚀 દરરોજનું ઓટોમેટિક Top BUY લિસ્ટ")
    price_filter = st.radio("કયા ભાવના શેર જોવા છે?", ["બધા શેર", "₹1 થી ₹150", "₹150 થી ₹1,000", "₹1,000 થી ઉપર"], horizontal=True)
    if st.button("🔄 આજનું નવું લિસ્ટ રિફ્રેશ કરો"):
        st.cache_data.clear()
        st.rerun()

    with st.spinner("મજબૂત BUY શેરો ફિલ્ટર થઈ રહ્યા છે..."):
        top_picks = []
        for sym in SCANNER_STOCKS:
            res = analyze_stock(sym)
            if res and res["score"] >= 65 and res["price"] > res["ema_50"]:
                p = res["price"]
                if price_filter == "₹1 થી ₹150" and not (1 <= p <= 150): continue
                elif price_filter == "₹150 થી ₹1,000" and not (150 < p <= 1000): continue
                elif price_filter == "₹1,000 થી ઉપર" and not (p > 1000): continue
                top_picks.append(res)

        top_picks = sorted(top_picks, key=lambda x: x["score"], reverse=True)
        if not top_picks:
            st.info("આ કેટેગરીમાં અત્યારે કોઈ શેર ફિલ્ટર થયો નથી.")
        else:
            for stock_item in top_picks[:15]:
                st.markdown(f"""
                <div class="card">
                    <div style="display:flex; justify-content:space-between; align-items:center;">
                        <div><b style="font-size:17px;">{stock_item['symbol']}</b> <span style="color:#8b949e;">| {stock_item['sector']}</span></div>
                        <span class="badge-buy">સ્કોર: {stock_item['score']}/100</span>
                    </div>
                    <p style="margin:6px 0; font-size:15px;">હાલનો ભાવ: <b>₹{stock_item['price']}</b> ({stock_item['day_chg']}%) | 200 EMA સપોર્ટ: ₹{stock_item['ema_200']}</p>
                    <small style="color:#58a6ff;">✅ {', '.join(stock_item['good'][:2])}</small>
                </div>
                """, unsafe_allow_html=True)

with tab4:
    st.subheader("🔍 કોઈપણ શેરનું પૂરેપૂરું ચેકઅપ (NSE / BSE)")
    search_sym = st.text_input("કંપનીનું નામ કે સિમ્બોલ લખો (દા.ત. CUPID, BSE, SUZLON):")
    if search_sym:
    with st.spinner(f"{search_sym.upper()} નો પૂરો ડેટા ચેક થઈ રહ્યો છે..."):
            detail = analyze_stock(search_sym)
            if not detail:
                st.error("❌ આ શેરનો ડેટા મળ્યો નથી. સાચો NSE/BSE સિમ્બોલ લખો.")
            else:
                st.markdown(f"""
                <div class="card">
                    <div style="display:flex; justify-content:space-between; align-items:center;">
                        <h3>{detail['name']} ({detail['symbol']})</h3>
                        <span class="{detail['watch_badge']}">{detail['watch_status']}</span>
                    </div>
                    <h2>₹{detail['price']} <span style="font-size:15px; color:#8b949e;">({detail['day_chg']}%)</span></h2>
                    <p><b>📌 એન્ટ્રી પ્લાન:</b> {detail['watch_plan']}</p>
                </div>
                """, unsafe_allow_html=True)

                c1, c2, c3, c4 = st.columns(4)
                c1.metric("સ્માર્ટ સ્કોર", f"{detail['score']}/100")
                c2.metric("મોટા રોકાણકારો", f"{detail['inst_hold']}%")
                c3.metric("પ્રમોટર હોલ્ડિંગ", f"{detail['insider_hold']}%")
                c4.metric("નફાનો ગ્રોથ", f"{detail['earn_growth']}%")

                col_g, col_b = st.columns(2)
                with col_g:
                    st.markdown("#### 🟢 સારી બાબતો")
                    for g in detail["good"]:
                        st.write(f"• {g}")
                with col_b:
                    st.markdown("#### 🔴 ધ્યાન રાખવા જેવી બાબતો")
                    if detail["bad"]:
                        for b in detail["bad"]:
                            st.write(f"• {b}")
                    else:
                        st.write("• હાલમાં કોઈ મોટું જોખમ દેખાતું નથી.")

                st.markdown("#### 📰 તાજા ન્યૂઝ અને કંપનીના ફેરફાર")
                if detail["news"]:
                    for n in detail["news"]:
                        title = n.get("title") or n.get("content", {}).get("title", "સમાચાર")
                        st.markdown(f"• {title}")
                else:
                    st.caption("તાજા ન્યૂઝ ઉપલબ્ધ નથી.")
