import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import google.generativeai as genai
from streamlit_autorefresh import st_autorefresh
from datetime import datetime
import time
import requests

# Import detector
from detector import AnomalyDetector

# Configure Streamlit page for premium look
st.set_page_config(
    page_title="⚡ FlashQuake Terminal",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded"
)

# --- Real-Time Market Mover Scraping Helper ---
def fetch_dynamic_tickers(screener_mode):
    if "Most Active" in screener_mode:
        market_type = "most-active"
    elif "Top Gainers" in screener_mode:
        market_type = "gainers"
    elif "Top Losers" in screener_mode:
        market_type = "losers"
    else:
        return []
        
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    url = f"https://finance.yahoo.com/markets/stocks/{market_type}/?start=0&count=25"
    try:
        import re
        from bs4 import BeautifulSoup
        response = requests.get(url, headers=headers, timeout=10)
        if response.status_code == 200:
            soup = BeautifulSoup(response.text, 'html.parser')
            tickers = []
            for link in soup.find_all('a', href=True):
                href = link['href']
                match = re.search(r'/quote/([A-Z0-9.\-]+)/?$', href)
                if match:
                    symbol = match.group(1)
                    if symbol not in tickers and symbol.isalpha() and len(symbol) <= 5:
                        tickers.append(symbol)
            return tickers[:20]
    except Exception as e:
        st.sidebar.error(f"실시간 무버 로드 실패: {e}")
    return []

# Timezone converter helper (convert timestamp to user OS local timezone)
def to_local_time(ts):
    try:
        if ts.tzinfo is not None:
            return ts.astimezone(None)
        return ts
    except Exception:
        return ts

# --- Local Rule-based Simulation Fallback Engine ---
def generate_mock_analysis(ticker, price, volume_ratio, pct_change, z_score):
    thesis = []
    # 1. Trend and Volume description
    if volume_ratio >= 3.0 and pct_change >= 2.0:
        thesis.append(f"🔥 **거래량 동반 돌파**: 평균 대비 **{volume_ratio:.1f}배**의 거래량 폭발과 함께 **{pct_change:+.2f}%** 급등하여 강력한 상승 모멘텀을 형성하고 있습니다.")
        if z_score >= 2.5:
            thesis.append(f"📈 **기관/세력 매수 유입 추정**: Z-score 변동성 지수가 **{z_score:.1f}**로 극단적 수준에 도달하여 단순 노이즈가 아닌 강력한 세력 매집 세력의 유입 가능성이 극도로 높습니다.")
        else:
            thesis.append(f"📈 **점진적 매수 유입**: 변동성 지수 Z-score는 **{z_score:.1f}**로 완만하여, 분할 매수 형태로 호가를 끌어올리는 안정적인 매집 형태를 띄고 있습니다.")
    elif volume_ratio >= 3.0:
        thesis.append(f"🌊 **대량 거래 유입 (가격 보합)**: 평균 대비 **{volume_ratio:.1f}배**의 비정상적 대량 거래량이 포착되었으나 가격 변동은 **{pct_change:+.2f}%**로 제한적입니다.")
        thesis.append("🔍 **바닥권 매집 vs 고점 물량 정리**: 주가 위치에 따라 바닥권에서의 매집 완료 단계이거나, 고점 부근에서 물량을 넘기는 횡보 과정일 수 있으므로 1분봉 이평선 지지선을 세밀히 추적해야 합니다.")
    elif pct_change >= 2.5:
        thesis.append(f"⚡ **단기 가격 오버슈팅**: 거래량 동반 없이 1분간 **{pct_change:+.2f}%** 급등하여 일시적인 호가 공백을 이용한 상승세를 보이고 있습니다.")
        thesis.append("⚠️ **낙폭 트랩(Bull Trap) 주의**: 후속 대량 거래량이 유입되지 않을 경우 급격한 원위치 회귀(장대음봉)가 발생할 수 있어 신규 진입 시 리스크가 매우 큽니다.")
    else:
        thesis.append(f"횡보 구간 내 미세 변동 (거래량 **{volume_ratio:.1f}배**, 변동률 **{pct_change:+.2f}%**).")
        thesis.append("박스권 상단 돌파 또는 의미 있는 거래량 유입이 발생하기 전까지 관망 스탠스를 추천합니다.")

    # 2. Risk/Trading Advice
    if pct_change >= 0:
        if volume_ratio >= 3.0:
            thesis.append(f"🎯 **단기 대응 가이드**: 현 시점 기준 직전 돌파봉 시가 부근을 단기 손절선으로 잡고, 20분 이평선 지지 지속 여부를 관찰하며 눌림목 분할 진입이 유효합니다.")
        else:
            thesis.append(f"🎯 **단기 대응 가이드**: 거래량 확인이 필수적이며, 추격 매수보다는 20분 볼린저 밴드 중심선 부근 회귀 시 분할 매수 전략이 리스크 관리 측면에서 안전합니다.")
    else:
        thesis.append(f"🎯 **단기 대응 가이드**: 음봉 거래량이 실려 흘러내리는 경우, 섣부른 낙폭 과대 낙주 매매는 피하고 볼린저 밴드 하단 지지를 확인하는 편이 좋습니다.")

    return "\n".join(thesis[:3])

def generate_mock_top_picks(anomalies):
    if not anomalies:
        return "현재 스캔된 이상 징후 종목이 없어 추천 후보를 도출할 수 없습니다."
    
    # Sort anomalies by momentum score
    sorted_anom = sorted(anomalies, key=lambda x: x.get('momentum_score', 0), reverse=True)
    picks = []
    for idx, item in enumerate(sorted_anom[:2]):
        t = item['ticker']
        vol_ratio = item['volume_ratio']
        pct = item['pct_change']
        local_time_lbl = to_local_time(item['time']).strftime("%m-%d %H:%M")
        
        thesis = f"거래량 {vol_ratio:.1f}배 및 {pct:+.2f}% 가격 돌파. "
        if vol_ratio >= 3.0 and pct >= 2.0:
            thesis += "대량 거래량이 동반된 강력한 돌파 패턴으로 모멘텀 신뢰도가 극히 높습니다."
        elif vol_ratio >= 2.5:
            thesis += "완만한 거래량 실림과 함께 상승세가 진행 중이나, 급격한 호가 변동에 유의하세요."
        else:
            thesis += "⚠️ 거래량 미동반 상승으로 가짜 돌파(Bull Trap) 및 급변침 리스크가 매우 큽니다. 추격 매수 금지."
            
        picks.append(f"{idx+1}. 🔥 **{t}** (시간: {local_time_lbl}) - {thesis}")
        
    return "\n".join(picks)

# --- Unified LLM API Client ---
def call_llm_api(provider, api_key, model, prompt):
    if not api_key:
        raise ValueError("API Key가 입력되지 않았습니다.")
        
    if "Groq" in provider:
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
        payload = {
            "model": model,
            "messages": [
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.2
        }
        response = requests.post("https://api.groq.com/openai/v1/chat/completions", json=payload, headers=headers, timeout=10)
        if response.status_code == 429:
            raise Exception("Groq API 호출 한도(Rate Limit) 초과")
        elif response.status_code != 200:
            raise Exception(f"Groq API 오류 (Status {response.status_code}): {response.text}")
        response_data = response.json()
        return response_data['choices'][0]['message']['content'].strip()
    else:
        # Gemini API
        genai.configure(api_key=api_key)
        model_instance = genai.GenerativeModel(model)
        response = model_instance.generate_content(prompt)
        return response.text.strip()

# Custom premium CSS for Cyberpunk / Trading Terminal Look
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Outfit:wght@400;600;800&family=JetBrains+Mono:wght@400;700&display=swap');

    /* Global Body styling */
    .stApp {
        background-color: #080a0f;
        color: #e2e8f0;
        font-family: 'Outfit', sans-serif;
    }
    
    /* Custom Scrollbars */
    ::-webkit-scrollbar {
        width: 8px;
        height: 8px;
    }
    ::-webkit-scrollbar-track {
        background: #080a0f;
    }
    ::-webkit-scrollbar-thumb {
        background: #1e293b;
        border-radius: 4px;
    }
    ::-webkit-scrollbar-thumb:hover {
        background: #334155;
    }
    
    /* Header Terminal Box */
    .terminal-header {
        background: linear-gradient(135deg, #0f172a 0%, #020617 100%);
        border: 1px solid #1e293b;
        border-bottom: 2px solid #00f0ff;
        border-radius: 12px;
        padding: 20px;
        margin-bottom: 20px;
        text-align: center;
        box-shadow: 0 8px 30px rgba(0, 240, 255, 0.05);
    }
    .terminal-header h1 {
        font-family: 'Outfit', sans-serif;
        font-weight: 800;
        font-size: 2.3rem;
        letter-spacing: -0.05em;
        margin: 0;
        background: linear-gradient(90deg, #00f0ff 0%, #d946ef 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
    }
    .terminal-header p {
        color: #64748b;
        font-size: 0.95rem;
        margin-top: 6px;
        margin-bottom: 0;
    }
    
    /* Scrolling Ticker Tape using marquee */
    .ticker-wrap {
        width: 100%;
        overflow: hidden;
        background-color: #0b0f19;
        border: 1px solid #1e293b;
        border-radius: 8px;
        padding: 8px 0;
        margin-bottom: 20px;
        box-shadow: inset 0 2px 8px rgba(0, 0, 0, 0.5);
    }
    .ticker-wrap marquee {
        vertical-align: middle;
    }
    .ticker-item {
        display: inline-block;
        padding: 0 25px;
        font-size: 0.85rem;
        font-family: 'JetBrains Mono', monospace;
        color: #94a3b8;
        border-right: 1px solid #1e293b;
    }
    .ticker-symbol {
        font-weight: 700;
        color: #e2e8f0;
    }
    .ticker-green {
        color: #00ff88;
        font-weight: 700;
    }
    .ticker-red {
        color: #ff3366;
        font-weight: 700;
    }
    
    /* Card design for live anomalies */
    .anomaly-card {
        background: rgba(15, 23, 42, 0.4);
        border: 1px solid rgba(255, 255, 255, 0.05);
        border-left: 4px solid #3b82f6;
        border-radius: 8px;
        padding: 14px;
        margin-bottom: 12px;
        transition: all 0.2s ease-in-out;
    }
    .anomaly-card:hover {
        border-left-width: 6px;
        background: rgba(15, 23, 42, 0.6);
        box-shadow: 0 4px 12px rgba(0, 240, 255, 0.03);
    }
    .card-top {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 6px;
    }
    .card-ticker {
        font-size: 1.1rem;
        font-weight: 700;
        color: #ffffff;
    }
    .card-price {
        font-family: 'JetBrains Mono', monospace;
        font-weight: 700;
        font-size: 1.05rem;
    }
    .card-details {
        display: flex;
        justify-content: space-between;
        font-size: 0.8rem;
        color: #94a3b8;
    }
    
    /* Recommendation Card Styling */
    .rec-card {
        background: linear-gradient(135deg, rgba(239, 68, 68, 0.05) 0%, rgba(217, 70, 239, 0.05) 100%);
        border: 1px solid rgba(217, 70, 239, 0.3);
        border-radius: 12px;
        padding: 16px;
        margin-bottom: 25px;
        box-shadow: 0 0 15px rgba(217, 70, 239, 0.05);
    }
    .rec-card-title {
        color: #d946ef;
        font-weight: 800;
        font-size: 1.05rem;
        margin-bottom: 10px;
        display: flex;
        align-items: center;
        gap: 8px;
    }
    .rec-item {
        background: rgba(2, 6, 23, 0.6);
        border: 1px solid rgba(255, 255, 255, 0.03);
        border-radius: 8px;
        padding: 10px 14px;
        margin-bottom: 8px;
        font-size: 0.9rem;
    }
    
    /* AI Copilot card */
    .copilot-card {
        background: linear-gradient(135deg, rgba(88, 28, 135, 0.15) 0%, rgba(15, 23, 42, 0.3) 100%);
        border: 1px solid rgba(168, 85, 247, 0.3);
        border-radius: 12px;
        padding: 20px;
        box-shadow: 0 4px 20px rgba(168, 85, 247, 0.08);
    }
    .copilot-title {
        color: #c084fc;
        font-weight: 700;
        font-size: 1.1rem;
        margin-bottom: 12px;
        display: flex;
        align-items: center;
        gap: 8px;
        border-bottom: 1px solid rgba(168, 85, 247, 0.2);
        padding-bottom: 8px;
    }
    .copilot-content {
        color: #e2e8f0;
        font-size: 0.95rem;
        line-height: 1.6;
        border-left: 3px solid #d946ef;
        padding-left: 14px;
        background: rgba(2, 6, 23, 0.4);
        padding: 12px;
        border-radius: 0 8px 8px 0;
    }
    
    /* Premium Status Cards Dashboard */
    .status-container {
        display: flex;
        flex-direction: row;
        justify-content: space-between;
        align-items: center;
        gap: 16px;
        margin-bottom: 24px;
        width: 100%;
    }
    .status-card {
        flex: 1;
        background: rgba(15, 23, 42, 0.45);
        border: 1px solid rgba(255, 255, 255, 0.05);
        border-radius: 12px;
        padding: 16px;
        text-align: center;
        box-shadow: 0 4px 20px rgba(0, 0, 0, 0.15);
        transition: all 0.3s ease;
    }
    .status-card:hover {
        transform: translateY(-2px);
        background: rgba(15, 23, 42, 0.6);
        border-color: rgba(0, 240, 255, 0.2);
    }
    .status-card-label {
        font-family: 'Outfit', sans-serif;
        font-size: 0.75rem;
        font-weight: 600;
        color: #64748b;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        margin-bottom: 6px;
    }
    .status-card-value {
        font-family: 'JetBrains Mono', monospace;
        font-size: 1.15rem;
        font-weight: 700;
        color: #e2e8f0;
    }
</style>
""", unsafe_allow_html=True)

# Ticker Presets (LTC and BCH replace delisted SUI/APT)
PRESETS = {
    "S&P 500 Tech Stocks (대형 기술주)": [
        "AAPL", "MSFT", "GOOGL", "AMZN", "NVDA", "TSLA", "META", "NFLX", "AMD", "INTC",
        "AVGO", "QCOM", "ADBE", "CRM", "CSCO", "ORCL", "TXN", "AMAT", "MU", "LRCX"
    ],
    "Popular Penny Stocks (인기 동전주)": [
        "SNDL", "NIO", "LCID", "SOUN", "GNS", "BTBT", "HOLO", "OPTT", "JAGX", "SOXS"
    ],
    "Crypto Pairs (가상자산)": [
        "BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "DOGE-USD", "ADA-USD",
        "AVAX-USD", "LINK-USD", "LTC-USD", "BCH-USD"
    ]
}

# --- Initialize session states ---
if 'selected_ticker' not in st.session_state:
    st.session_state['selected_ticker'] = ""
if 'ai_analyses' not in st.session_state:
    st.session_state['ai_analyses'] = {}
if 'ai_analyses_is_mock' not in st.session_state:
    st.session_state['ai_analyses_is_mock'] = {}
if 'prev_anomalies_tickers' not in st.session_state:
    st.session_state['prev_anomalies_tickers'] = []
if 'market_picks' not in st.session_state:
    st.session_state['market_picks'] = ""
if 'market_picks_is_mock' not in st.session_state:
    st.session_state['market_picks_is_mock'] = False

# --- Sidebar Config ---
st.sidebar.title("⚡ TERMINAL CONFIG")

# AI Engine Provider Selector
ai_provider = st.sidebar.selectbox(
    "AI Engine Provider",
    ["Groq API (권장 - 무료/무제한)", "Gemini API (무료 - 일일 20회)"],
    index=0
)

# Safely load API Keys from st.secrets (will look up .streamlit/secrets.toml locally or Cloud Secrets online)
default_groq_key = st.secrets.get("GROQ_API_KEY", "")
default_gemini_key = st.secrets.get("GEMINI_API_KEY", "")

# Dynamic Config based on Provider
if ai_provider == "Groq API (권장 - 무료/무제한)":
    st.sidebar.markdown("🔑 [Groq Console에서 무료 API Key 발급받기](https://console.groq.com/keys)")
    api_key = st.sidebar.text_input(
        "Groq API Key", 
        type="password",
        value=default_groq_key
    )
    api_model = st.sidebar.selectbox(
        "Generative Model",
        ["llama-3.1-8b-instant", "llama-3.3-70b-versatile"],
        index=0
    )
    st.sidebar.info(
        "💡 **Groq 안내**\n\n"
        "Groq은 일일 사용 한도가 매우 넉넉하여 **AI Auto Copilot(자동 분석)**을 켜두고 사용하셔도 일일 할당량 걱정이 없습니다!"
    )
else:
    api_key = st.sidebar.text_input(
        "Gemini API Key", 
        type="password",
        value=default_gemini_key
    )
    api_model = st.sidebar.selectbox(
        "Generative Model",
        ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-1.5-flash"],
        index=0
    )
    st.sidebar.warning(
        "⚠️ **Gemini 일일 제한 경고**\n\n"
        "제공해 주신 무료 API Key는 하루 최대 **20회 호출 제한**이 있습니다. 한도를 보호하기 위해 **AI Auto Copilot**을 끄는 것을 권장합니다."
    )

# Auto-run AI trigger (Disabled by default to protect daily API limits)
auto_run = st.sidebar.checkbox("AI Auto Copilot (자동 분석)", value=False)

# Forced Simulation / Mock Mode
use_simulation = st.sidebar.checkbox(
    "AI 시뮬레이션 모드 활성화 (API 미사용)", 
    value=False,
    help="API Key가 없거나 호출 한도 초과(429) 시 로컬 알고리즘 기반 기술 분석을 실행합니다."
)

# Target list selectbox
screener_mode = st.sidebar.selectbox(
    "Watchlist Target",
    [
        "실시간 거래대금 상위 (Most Active)", 
        "실시간 가격상승 상위 (Top Gainers)", 
        "실시간 가격하락 상위 (Top Losers)",
        "S&P 500 Tech Stocks (대형 기술주)", 
        "Popular Penny Stocks (인기 동전주)", 
        "Crypto Pairs (가상자산)", 
        "사용자 정의 리스트"
    ],
    index=0
)

# Custom input / dynamic fetching
if screener_mode == "사용자 정의 리스트":
    custom_input = st.sidebar.text_area(
        "Custom Tickers (comma separated)", 
        value="SNDL, NIO, BTC-USD, AAPL"
    )
    tickers = [t.strip().upper() for t in custom_input.split(",") if t.strip()]
elif screener_mode in PRESETS:
    tickers = PRESETS[screener_mode]
else:
    with st.spinner("야후 파이낸스 마켓 무버 수집 중..."):
        tickers = fetch_dynamic_tickers(screener_mode)
    if not tickers:
        st.sidebar.warning("실시간 무버 획득 실패. 기본 동전주 목록으로 대체합니다.")
        tickers = PRESETS["Popular Penny Stocks (인기 동전주)"]

# Threshold slider
volume_threshold = st.sidebar.slider(
    "Volume Threshold (x)", 
    min_value=1.5, 
    max_value=10.0, 
    value=5.0, 
    step=0.5
)

# Refresh slider
refresh_option = st.sidebar.selectbox(
    "Refresh Loop",
    ["30초", "60초", "2분", "수동 갱신"]
)

refresh_intervals = {
    "30초": 30000,
    "60초": 60000,
    "2분": 120000,
    "수동 갱신": None
}

interval_ms = refresh_intervals[refresh_option]
if interval_ms:
    st_autorefresh(interval=interval_ms, key="screener_refresh")

# --- App Header Terminal Box ---
st.markdown("""
<div class="terminal-header">
    <h1>⚡ FLASHQUAKE ALPHA TERMINAL</h1>
    <p>Live Institutional Order Flow and High-Volatility Outlier Engine</p>
</div>
""", unsafe_allow_html=True)

# --- Caching Data Download ---
@st.cache_data(ttl=25)
def get_raw_market_data(tickers_tuple):
    # Enable prepost=True to fetch crypto 24/7 and stocks pre/post sessions
    d = AnomalyDetector(list(tickers_tuple))
    return d.fetch_latest_data()

# Fetch raw data
tickers_tuple = tuple(tickers)
with st.spinner("Downloading real-time feeds..."):
    raw_data = get_raw_market_data(tickers_tuple)

# Process Anomalies
detector = AnomalyDetector(tickers, volume_threshold=volume_threshold)
anomalies = detector.detect_anomalies(raw_data)

# Filter out anomalies with extremely low volume ratio (e.g. < 0.5) to avoid zero-volume post-market noise
anomalies = [a for a in anomalies if a['volume_ratio'] >= 0.5]

# Sort anomalies by composite momentum score with strict volume confirmation weighting
for item in anomalies:
    z_score_val = max(item['return_zscore'], 0.1)
    vol_ratio_val = max(item['volume_ratio'], 0.1)
    
    # Multiplicative base score (high volume * high price change)
    base_score = z_score_val * vol_ratio_val
    
    # Provide bonus points for confirmed breakout signals
    signal_bonus = 0.0
    if item['is_vp_surge']:
        signal_bonus += 8.0  # Strongest signal
    if item['is_volatility_spring']:
        signal_bonus += 4.0  # Bollinger Band breakout with volume >= 2.0x
        
    item['momentum_score'] = base_score + signal_bonus

anomalies = sorted(anomalies, key=lambda x: x['momentum_score'], reverse=True)

# --- Live Scrolling Marquee Ticker Tape ---
if not raw_data.empty:
    ticker_items_html = ""
    for t in tickers[:15]:  # Display first 15 tickers
        try:
            if isinstance(raw_data.columns, pd.MultiIndex):
                df = raw_data[t].dropna(subset=['Close'])
            else:
                df = raw_data.dropna(subset=['Close'])
                
            if not df.empty:
                current_price = df['Close'].iloc[-1]
                pct = df['Close'].pct_change().iloc[-1] * 100
                color_class = "ticker-green" if pct >= 0 else "ticker-red"
                sign = "+" if pct >= 0 else ""
                
                ticker_items_html += f'<span class="ticker-item"><span class="ticker-symbol">{t}</span> <span>${current_price:.2f}</span> <span class="{color_class}">{sign}{pct:.2f}%</span></span>'
        except Exception:
            pass
            
    st.html(f"""
<div class="ticker-wrap">
    <marquee behavior="scroll" direction="left" scrollamount="5" onmouseover="this.stop();" onmouseout="this.start();">
        {ticker_items_html}
    </marquee>
</div>
""")

# --- Sound Notification for New Anomalies ---
current_anom_tickers = [a['ticker'] for a in anomalies]
prev_anom_tickers = st.session_state['prev_anomalies_tickers']
new_anomalies = [t for t in current_anom_tickers if t not in prev_anom_tickers]

if new_anomalies:
    st.components.v1.html(
        """
        <script>
        var context = new (window.AudioContext || window.webkitAudioContext)();
        function playAlert() {
            var osc = context.createOscillator();
            var gain = context.createGain();
            osc.connect(gain);
            gain.connect(context.destination);
            osc.frequency.setValueAtTime(587.33, context.currentTime); // D5
            osc.frequency.setValueAtTime(880, context.currentTime + 0.15); // A5
            gain.gain.setValueAtTime(0.08, context.currentTime);
            gain.gain.exponentialRampToValueAtTime(0.01, context.currentTime + 0.4);
            osc.start();
            osc.stop(context.currentTime + 0.45);
        }
        playAlert();
        </script>
        """,
        height=0
    )
st.session_state['prev_anomalies_tickers'] = current_anom_tickers

# --- Status Cards ---
now_str = datetime.now().strftime("%H:%M:%S")
is_market_empty = raw_data.empty

st.markdown(f"""
<div class="status-container">
    <div class="status-card">
        <div class="status-card-label">Watchlist Count</div>
        <div class="status-card-value">{len(tickers)} Tickers</div>
    </div>
    <div class="status-card" style="border-bottom: 2px solid #ef4444;">
        <div class="status-card-label">Active Signals</div>
        <div class="status-card-value" style="color: #ff3366;">{len(anomalies)} Alerts</div>
    </div>
    <div class="status-card">
        <div class="status-card-label">Network Pipeline</div>
        <div class="status-card-value" style="color: {'#ff3366' if is_market_empty else '#00ff88'};">
            {'CONNECTION OFFLINE' if is_market_empty else 'STABLE'}
        </div>
    </div>
    <div class="status-card">
        <div class="status-card-label">Local Sync Time</div>
        <div class="status-card-value" style="color: #00f0ff;">{now_str}</div>
    </div>
</div>
""", unsafe_allow_html=True)

# --- Real-time Market Pick (Top-picks Recommendation Panel) ---
if not is_market_empty and anomalies:
    # Determine if we should run in simulation mode
    is_picks_mock = st.session_state.get('market_picks_is_mock', False) or use_simulation or not api_key
    
    provider_name = "Groq" if "Groq" in ai_provider else "Gemini"
    title_text = f"🔥 {provider_name} AI 실시간 탑픽 추천 (Top 2 Picks)"
    if is_picks_mock:
        title_text += " <span style='font-size: 0.8rem; color: #a855f7; background: rgba(168, 85, 247, 0.15); padding: 2px 6px; border-radius: 4px; margin-left: 8px;'>[시뮬레이션 모드]</span>"
        
    # Build internal HTML representation (flat to prevent leading spaces triggering code-block markdown)
    rec_content_html = ""
    if st.session_state.get('market_picks'):
        text_color = "#fbd5c0" if not is_picks_mock else "#e2e8f0"
        content_clean = st.session_state['market_picks'].replace('\n', '<br>')
        rec_content_html = f'<div style="font-size: 0.95rem; color: {text_color}; line-height: 1.6;">{content_clean}</div>'
    else:
        rec_content_html = '<div style="font-size: 0.9rem; color: #64748b; line-height: 1.6;">아직 추천 분석이 실행되지 않았습니다. 아래 실행 버튼을 클릭하면 실시간 AI 분석이 구동됩니다.</div>'

    html_payload = f'<div class="rec-card"><div class="rec-card-title">{title_text}</div>{rec_content_html}</div>'
    st.markdown(html_payload, unsafe_allow_html=True)
    
    # Render layout columns for trigger button
    btn_lbl = "🔮 모의 탑픽 분석 실행" if is_picks_mock else "🔮 AI 탑픽 분석 실행 (한도 차감)"
    col_rec_left, col_rec_right = st.columns([2.2, 1.8])
    with col_rec_left:
        st.caption("※ 실시간 급등 모멘텀과 거래량 지표가 균형 있게 폭발한 탑 2 후보를 도출합니다.")
    with col_rec_right:
        if st.button(btn_lbl, use_container_width=True, key="run_top_picks_button"):
            if is_picks_mock:
                mock_res = generate_mock_top_picks(anomalies)
                st.session_state['market_picks'] = mock_res
                st.session_state['market_picks_is_mock'] = True
                st.rerun()
            else:
                market_summary = ""
                for idx, item in enumerate(anomalies[:8]):
                    local_time_item = to_local_time(item['time'])
                    time_str = local_time_item.strftime("%m-%d %H:%M")
                    market_summary += f"- {idx+1}. Ticker: {item['ticker']} | Price: ${item['close']:.4f} | Vol Ratio: {item['volume_ratio']:.1f}x | Return: {item['pct_change']:.2f}% | Z-score: {item['return_zscore']:.1f} | Local Time: {time_str}\n"
                    
                with st.spinner("AI analyzing best breakout setups..."):
                    try:
                        prompt = f"""
                        You are an elite hedge fund momentum scanner.
                        Here is the list of active market anomalies ranked by momentum:
                        {market_summary}
                        
                        Compare these anomalies and recommend the TOP 2 (EXACTLY TWO) most promising candidates to trade or analyze first.
                        
                        CRITICAL INSTRUCTIONS:
                        1. You must output EXACTLY two picks. Do not list 3 picks, do not list 1 pick.
                        2. Do not include any introduction, greeting, summary, or conversational text.
                        3. Absolutely NO conversational text or comparison footnotes at the end (e.g., do NOT write things like "위 3개 중에서... 제외하고 추천합니다").
                        
                        Crucial Evaluation Rules for "Fake Breakouts (가짜 돌파)":
                        - A real breakout MUST be confirmed by high volume (Volume Ratio >= 3.0x).
                        - If volume ratio is low (e.g. < 2.5x), it has a very high chance of being a fake breakout (Bull Trap / 단순 노이즈).
                        
                        For each recommended ticker:
                        - If the volume ratio is low (< 2.5x), you must explicitly append: "⚠️ 거래량 부족으로 가짜 돌파(Bull Trap) 위험이 높습니다."
                        
                        Output format (Korean, exactly 2 lines):
                        1. 🔥 **[Ticker1]** (시간: [Local Time]) - [Short day-trader thesis in Korean. Be bold and brief.]
                        2. 🔥 **[Ticker2]** (시간: [Local Time]) - [Short day-trader thesis in Korean. Be bold and brief.]
                        """
                        response_text = call_llm_api(ai_provider, api_key, api_model, prompt)
                        st.session_state['market_picks'] = response_text
                        st.session_state['market_picks_is_mock'] = False
                        st.rerun()
                    except Exception as e:
                        err_msg = str(e)
                        st.warning(f"⚠️ API 호출 오류가 발생하여 시뮬레이션 모드로 전환합니다. (사유: {err_msg})")
                        mock_res = generate_mock_top_picks(anomalies)
                        st.session_state['market_picks'] = mock_res
                        st.session_state['market_picks_is_mock'] = True
                        time.sleep(2)
                        st.rerun()

if is_market_empty:
    st.error("⚠️ 데이터를 다운로드할 수 없습니다. 종목 코드(Ticker)를 확인하시거나 네트워크 상태를 확인하세요.")
else:
    # Set default selectable list
    if not anomalies:
        selectable_tickers = sorted(tickers)
    else:
        selectable_tickers = list(dict.fromkeys([item['ticker'] for item in anomalies]))
        
    # Auto-focus logic: If current selected ticker is not active/available, auto-select index 0 (strongest outlier)
    if st.session_state['selected_ticker'] not in selectable_tickers:
        st.session_state['selected_ticker'] = selectable_tickers[0] if selectable_tickers else ""

    # --- Columns Layout ---
    col1, col2 = st.columns([1.05, 0.95])
    
    with col1:
        st.subheader("🚨 실시간 감지 시그널 피드")
        if not anomalies:
            st.info("현재 감시 조건에 부합하는 가격/거래량 급등 종목이 없습니다.")
        else:
            # We display detailed premium Glassmorphism cards for the top anomalies
            for item in anomalies[:3]:  # Top 3 anomalies shown as premium cards
                # Format to user local timezone
                local_time_item = to_local_time(item['time'])
                time_lbl = local_time_item.strftime("%H:%M:%S")
                
                # Check anomaly category
                types = []
                border_color = "#3b82f6"  # blue default
                if item['is_vp_surge']:
                    types.append("Volume-Price Surge 🔥")
                    border_color = "#f97316"  # orange
                elif item['is_price_surge']:
                    types.append("Price Momentum 📈")
                    border_color = "#10b981"  # green
                else:
                    if item['is_volume_flash']:
                        types.append("Volume Spike 🌊")
                        border_color = "#d946ef"  # purple
                    if item['is_volatility_spring']:
                        types.append("BB Breakout ⚡")
                
                types_desc = " | ".join(types)
                price_color = "#00ff88" if item['pct_change'] >= 0 else "#ff3366"
                price_formatted = f"{item['close']:.4f}" if item['close'] < 2.0 else f"{item['close']:.2f}"
                
                st.markdown(f"""
                <div class="anomaly-card" style="border-left-color: {border_color};">
                    <div class="card-top">
                        <span class="card-ticker">{item['ticker']}</span>
                        <span class="card-price" style="color: {price_color};">${price_formatted} ({"+" if item['pct_change'] >= 0 else ""}{item['pct_change']:.2f}%)</span>
                    </div>
                    <div class="card-details">
                        <span>거래량 배수: <b>{item['volume_ratio']:.2f}x</b></span>
                        <span>분석 시간: <b>{time_lbl}</b></span>
                        <span style="color: {border_color}; font-weight: 700;">{types_desc}</span>
                    </div>
                </div>
                """, unsafe_allow_html=True)
                
            st.write("---")
            
            # Detailed Grid representation for all active anomalies
            anomaly_records = []
            for item in anomalies:
                local_time_item = to_local_time(item['time'])
                
                types = []
                if item['is_vp_surge']:
                    types.append("거래량+가격 🔥")
                elif item['is_price_surge']:
                    types.append("가격 급등 📈")
                else:
                    if item['is_volume_flash']:
                        types.append("거래량 폭발 🌊")
                    if item['is_volatility_spring']:
                        types.append("밴드 돌파 ⚡")
                
                anomaly_records.append({
                    "종목": item['ticker'],
                    "감지 시간(현지)": local_time_item.strftime("%H:%M:%S"),
                    "현재가": f"${item['close']:.4f}" if item['close'] < 2.0 else f"${item['close']:.2f}",
                    "거래량 비율": f"{item['volume_ratio']:.2f}배",
                    "상승률(1분)": f"{item['pct_change']:.2f}%",
                    "모멘텀 강도": f"{item['momentum_score']:.2f}",
                    "신호 종류": " & ".join(types)
                })
            
            df_anomalies = pd.DataFrame(anomaly_records)
            st.dataframe(df_anomalies, use_container_width=True, hide_index=True)
            
    with col2:
        chart_hdr_col, chart_sel_col = st.columns([1.6, 1.4])
        with chart_hdr_col:
            st.subheader(f"📈 {st.session_state['selected_ticker']} 실시간 차트 데크")
        with chart_sel_col:
            selected_ticker = st.selectbox(
                "🔍 포커스 분석 종목 선택",
                selectable_tickers,
                index=selectable_tickers.index(st.session_state['selected_ticker']) if st.session_state['selected_ticker'] in selectable_tickers else 0,
                label_visibility="collapsed",
                help="포커싱할 종목을 선택하면 모니터링 데크와 AI 코파일럿이 연동됩니다.",
                key="chart_focused_ticker_selector"
            )
            st.session_state['selected_ticker'] = selected_ticker
        
        # Extract selected ticker's DataFrame from raw_data
        try:
            if isinstance(raw_data.columns, pd.MultiIndex):
                ticker_df = raw_data[selected_ticker].dropna(subset=['Close'])
            else:
                ticker_df = raw_data.dropna(subset=['Close'])
                
            if ticker_df.empty:
                st.warning(f"{selected_ticker}의 상세 데이터를 불러올 수 없습니다.")
            else:
                ticker_df = ticker_df.copy()
                
                # Convert ticker_df Datetime index to user local time zone
                # Convert the index elements individually or convert the index
                if ticker_df.index.tz is not None:
                    # Convert to local OS timezone
                    ticker_df.index = ticker_df.index.tz_convert(None)
                
                ticker_df['MA20'] = ticker_df['Close'].rolling(window=20).mean()
                ticker_df['STD20'] = ticker_df['Close'].rolling(window=20).std()
                ticker_df['Upper'] = ticker_df['MA20'] + 2 * ticker_df['STD20']
                ticker_df['Lower'] = ticker_df['MA20'] - 2 * ticker_df['STD20']
                
                # Show only last 60 minutes for readability
                plot_df = ticker_df.tail(60)
                
                # Plotly figure creation
                fig = make_subplots(
                    rows=2, cols=1, 
                    shared_xaxes=True, 
                    vertical_spacing=0.05, 
                    row_width=[0.23, 0.77]
                )
                
                # Premium shaded Volatility Channel (Bollinger Bands fill)
                fig.add_trace(go.Scatter(
                    x=plot_df.index, y=plot_df['Upper'], 
                    line=dict(color='rgba(0, 240, 255, 0.15)', width=1, dash='dash'),
                    name='밴드 상단', showlegend=False
                ), row=1, col=1)
                
                fig.add_trace(go.Scatter(
                    x=plot_df.index, y=plot_df['Lower'], 
                    line=dict(color='rgba(0, 240, 255, 0.15)', width=1, dash='dash'),
                    fill='tonexty', fillcolor='rgba(0, 240, 255, 0.03)',
                    name='밴드 하단', showlegend=False
                ), row=1, col=1)
                
                fig.add_trace(go.Scatter(
                    x=plot_df.index, y=plot_df['MA20'], 
                    line=dict(color='rgba(148, 163, 184, 0.25)', width=1),
                    name='이평선(20)', showlegend=True
                ), row=1, col=1)
                
                # Candlestick chart with TradingView neon styling
                fig.add_trace(go.Candlestick(
                    x=plot_df.index,
                    open=plot_df['Open'],
                    high=plot_df['High'],
                    low=plot_df['Low'],
                    close=plot_df['Close'],
                    name='1분봉 캔들',
                    increasing_line_color='#00ff88', 
                    decreasing_line_color='#ff3366',
                    increasing_fillcolor='#00ff88',
                    decreasing_fillcolor='#ff3366'
                ), row=1, col=1)
                
                # Volume bar with matching color coding
                vol_colors = ['#00ff88' if cl >= op else '#ff3366' for cl, op in zip(plot_df['Close'], plot_df['Open'])]
                fig.add_trace(go.Bar(
                    x=plot_df.index, 
                    y=plot_df['Volume'], 
                    name='거래량', 
                    marker_color=vol_colors,
                    opacity=0.6
                ), row=2, col=1)
                
                fig.update_layout(
                    template='plotly_dark',
                    plot_bgcolor='#080a0f',
                    paper_bgcolor='#080a0f',
                    xaxis_rangeslider_visible=False,
                    margin=dict(l=5, r=5, t=5, b=5),
                    height=420,
                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
                )
                
                # Subplot axes styling
                fig.update_xaxes(showgrid=True, gridcolor='#111827', gridwidth=1, griddash='dot', row=1, col=1)
                fig.update_yaxes(showgrid=True, gridcolor='#111827', gridwidth=1, griddash='dot', row=1, col=1)
                fig.update_xaxes(showgrid=True, gridcolor='#111827', gridwidth=1, griddash='dot', row=2, col=1)
                fig.update_yaxes(showgrid=True, gridcolor='#111827', gridwidth=1, griddash='dot', row=2, col=1)
                
                st.plotly_chart(fig, use_container_width=True)
                
                # --- AI Section ---
                st.write("---")
                
                # Check for cached analysis in session state
                cached_analysis = st.session_state['ai_analyses'].get(selected_ticker)
                is_anal_mock = st.session_state.get('ai_analyses_is_mock', {}).get(selected_ticker, False) or use_simulation or not api_key
                
                provider_name = "Groq" if "Groq" in ai_provider else "Gemini"
                
                # Use columns to align the Copilot header and the trigger button
                copilot_title_col, copilot_btn_col = st.columns([1.6, 1.4])
                with copilot_title_col:
                    st.markdown(f"### 🔮 {provider_name} AI Copilot 분석")
                with copilot_btn_col:
                    btn_txt = f"🔮 모의 분석 실행" if is_anal_mock else f"🔄 AI 분석 갱신"
                    run_btn = st.button(btn_txt, use_container_width=True, key=f"run_copilot_btn_{selected_ticker}")
                
                if cached_analysis:
                    copilot_title_text = f"🧠 {provider_name} 실시간 찰나의 해석 ({selected_ticker})"
                    if is_anal_mock:
                        copilot_title_text += " <span style='font-size: 0.8rem; color: #c084fc; background: rgba(168, 85, 247, 0.15); padding: 2px 6px; border-radius: 4px; margin-left: 8px;'>[시뮬레이션]</span>"
                    
                    content_clean = cached_analysis.replace('\n', '<br>')
                    copilot_html = f'<div class="copilot-card"><div class="copilot-title">{copilot_title_text}</div><div class="copilot-content">{content_clean}</div></div>'
                    st.markdown(copilot_html, unsafe_allow_html=True)
                
                # Context ratios
                active_anom = [a for a in anomalies if a['ticker'] == selected_ticker]
                current_ratio = active_anom[0]['volume_ratio'] if active_anom else 1.0
                
                # Calculate Return Standard Deviation and return Z-score
                temp_returns = ticker_df['Close'].pct_change()
                temp_ret_mean = temp_returns.rolling(window=20).mean().iloc[-1]
                temp_ret_std = temp_returns.rolling(window=20).std().iloc[-1]
                current_ret = temp_returns.iloc[-1]
                z_score = (current_ret - temp_ret_mean) / temp_ret_std if temp_ret_std > 0 else 0.0
                pct_change_val = current_ret * 100
                
                # Trigger analysis if manual button clicked OR auto_run enabled and no cache exists
                if run_btn or (auto_run and not cached_analysis):
                    if is_anal_mock:
                        mock_result = generate_mock_analysis(selected_ticker, ticker_df['Close'].iloc[-1], current_ratio, pct_change_val, z_score)
                        st.session_state['ai_analyses'][selected_ticker] = mock_result
                        st.session_state.setdefault('ai_analyses_is_mock', {})[selected_ticker] = True
                        st.rerun()
                    else:
                        with st.spinner(f"AI 코파일럿 분석 가동 중..."):
                            try:
                                # Compile recent 5 minutes text data for prompt
                                recent_5 = ticker_df.tail(5)
                                recent_data_text = ""
                                for idx, row in recent_5.iterrows():
                                    time_lbl = idx.strftime("%H:%M")
                                    recent_data_text += f"- Time: {time_lbl} | O: {row['Open']:.4f}, H: {row['High']:.4f}, L: {row['Low']:.4f}, C: {row['Close']:.4f}, V: {int(row['Volume'])}\n"
                                
                                prompt = f"""
                                You are an expert financial analyst and ultra-short-term momentum trader specializing in stocks and cryptocurrency.
                                Analyze this asset's anomalous market activity:
                                Ticker: {selected_ticker}
                                Current Price: ${ticker_df['Close'].iloc[-1]:.4f}
                                Current Volume: {int(ticker_df['Volume'].iloc[-1])}
                                Volume Spike Ratio: {current_ratio:.2f}x (vs past 20-min average)
                                Current 1-min Return: {pct_change_val:.2f}%
                                Return Z-score: {z_score:.2f} (Standardized Price Volatility offset)
                                
                                Recent 5-minute OHLCV bars:
                                {recent_data_text}
                                
                                Determine if this anomaly is likely a 'market maker / whale accumulation & breakout (세력 매집 및 출발 신호)' or 'mere noise / short squeeze trap / pump-and-dump (단순 노이즈 및 가짜 돌파)'.
                                Provide a very sharp, realistic 3-line analysis in Korean. Keep it extremely brief and tailored for active traders.
                                """
                                
                                analysis_result = call_llm_api(ai_provider, api_key, api_model, prompt)
                                
                                # Save to session state cache
                                st.session_state['ai_analyses'][selected_ticker] = analysis_result
                                st.session_state.setdefault('ai_analyses_is_mock', {})[selected_ticker] = False
                                st.rerun()
                                
                            except Exception as e:
                                err_msg = str(e)
                                st.warning(f"⚠️ API 오류가 발생하여 시뮬레이션 분석으로 대체합니다. (사유: {err_msg})")
                                mock_result = generate_mock_analysis(selected_ticker, ticker_df['Close'].iloc[-1], current_ratio, pct_change_val, z_score)
                                st.session_state['ai_analyses'][selected_ticker] = mock_result
                                st.session_state.setdefault('ai_analyses_is_mock', {})[selected_ticker] = True
                                time.sleep(2)
                                st.rerun()
                                
        except Exception as e:
            st.error(f"데이터 연동 중 오류 발생: {e}")
