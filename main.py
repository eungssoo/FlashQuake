import sys
import time
import logging
from datetime import datetime
from tabulate import tabulate
from detector import AnomalyDetector

# Setup basic logging to console, suppress verbose loggers
logging.basicConfig(level=logging.WARNING, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger("FlashQuake.main")
logger.setLevel(logging.INFO)

# 50 active major tickers in S&P 500 for robust anomaly scanning
TICKERS = [
    # Mega Tech
    "AAPL", "MSFT", "GOOGL", "AMZN", "NVDA", "TSLA", "META", "NFLX", "AMD", "INTC",
    # Finance
    "JPM", "BAC", "WFC", "C", "GS", "MS", "V", "MA", "AXP", "PYPL",
    # Biotech & Health
    "JNJ", "UNH", "PFE", "MRK", "ABBV", "LLY", "AMGN", "GILD", "BMY", "TMO",
    # Consumer & Retail
    "WMT", "HD", "PG", "KO", "PEP", "COST", "NKE", "MCD", "SBUX", "TGT",
    # Industrial & Energy
    "XOM", "CVX", "CAT", "GE", "HON", "MMM", "BA", "UNP", "UPS", "FDX"
]

def main():
    print("=" * 70)
    print("          FLASHQUAKE - EARLY ANOMALY SCANNER (Phase 1)")
    print("=" * 70)
    print(f"[*] Target Stock List Count: {len(TICKERS)} tickers")
    print("[*] Monitoring Interval: 30 seconds")
    print("[*] Scan Target: 1-minute bars (checking current vs. past 20-min baseline)")
    print("[*] Press Ctrl+C to exit.")
    print("=" * 70)
    
    detector = AnomalyDetector(TICKERS)
    
    loop_count = 0
    try:
        while True:
            loop_count += 1
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            print(f"\n[{loop_count}] Scanning starting at {now_str}...")
            
            # Fetch latest data
            raw_data = detector.fetch_latest_data()
            if raw_data.empty:
                print("[-] Failed to download data from yfinance. Retrying in 30 seconds...")
                time.sleep(30)
                continue
                
            # Run anomaly detection
            anomalies = detector.detect_anomalies(raw_data)
            
            # Format and output findings
            if not anomalies:
                print("[+] Scan complete: No anomalies detected in this cycle.")
            else:
                print(f"[ALERT] Found {len(anomalies)} tickers showing anomalies!")
                
                table_data = []
                for idx, item in enumerate(anomalies):
                    types = []
                    if item['is_volume_flash']:
                        types.append("Volume Flash Flood")
                    if item['is_volatility_spring']:
                        types.append("Volatility Spring")
                    
                    anomaly_desc = " & ".join(types)
                    
                    # Formatting timestamp (UTC / Local depending on yfinance data index)
                    time_str = item['time'].strftime("%Y-%m-%d %H:%M")
                    
                    table_data.append([
                        idx + 1,
                        item['ticker'],
                        time_str,
                        f"${item['close']:.2f}",
                        f"{item['volume_ratio']:.2f}x",
                        anomaly_desc
                    ])
                
                headers = ["#", "Ticker", "Bar Time (EST)", "Price", "Volume Ratio", "Anomaly Type"]
                print(tabulate(table_data, headers=headers, tablefmt="grid"))
            
            print("-" * 70)
            time.sleep(30)
            
    except KeyboardInterrupt:
        print("\n[!] Scanner terminated by user.")
    except Exception as e:
        logger.error(f"Unexpected error in main loop: {e}", exc_info=True)

if __name__ == '__main__':
    main()
