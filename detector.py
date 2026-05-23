import yfinance as yf
import pandas as pd
import numpy as np
import logging

logger = logging.getLogger("FlashQuake.detector")

class AnomalyDetector:
    def __init__(self, tickers, volume_threshold=5.0):
        """
        Anomaly Detector for stock prices and volumes.
        :param tickers: list of stock symbols
        :param volume_threshold: threshold for volume ratio (default 5.0, i.e. 500%)
        """
        self.tickers = tickers
        self.volume_threshold = volume_threshold

    def fetch_latest_data(self) -> pd.DataFrame:
        """
        Downloads latest 1-minute interval data for all tickers.
        Uses 2d period to ensure we have enough historical bars for indicators (BB 20, Volume MA 20).
        """
        try:
            logger.debug(f"Downloading data for {len(self.tickers)} tickers...")
            data = yf.download(
                tickers=self.tickers,
                period="2d",
                interval="1m",
                group_by="ticker",
                auto_adjust=True,
                prepost=True,  # Download pre-market & after-market + 24/7 crypto data
                progress=False,
                threads=False
            )
            return data
        except Exception as e:
            logger.error(f"Error fetching data from yfinance: {e}")
            return pd.DataFrame()

    def analyze_ticker(self, df: pd.DataFrame) -> dict:
        """
        Analyzes a single ticker's DataFrame for anomalies.
        :param df: DataFrame with Open, High, Low, Close, Volume
        :return: dict with analysis results, or None if insufficient data
        """
        required_cols = ['Open', 'High', 'Low', 'Close', 'Volume']
        if not all(col in df.columns for col in required_cols):
            return None
        
        df = df.dropna(subset=required_cols)
        
        # We need at least 21 bars (20 for Bollinger Bands/MA baseline, 1 for current bar)
        if len(df) < 21:
            return None

        # Extract series
        close_series = df['Close']
        volume_series = df['Volume']

        # 1. Bollinger Bands (20, 2)
        ma20 = close_series.rolling(window=20).mean()
        std20 = close_series.rolling(window=20).std()
        upper_band = ma20 + 2 * std20

        # 2. Return Z-Score calculations for price momentum
        returns = close_series.pct_change()
        ret_mean = returns.rolling(window=20).mean()
        ret_std = returns.rolling(window=20).std()

        # Get latest bar values
        current_time = df.index[-1]
        current_close = float(close_series.iloc[-1])
        current_open = float(df['Open'].iloc[-1])
        current_high = float(df['High'].iloc[-1])
        current_low = float(df['Low'].iloc[-1])
        current_volume = float(volume_series.iloc[-1])

        # Get prior 20 bars (excluding the current one) to calculate average volume baseline
        prev_volumes = volume_series.iloc[-21:-1]
        avg_volume_20 = float(prev_volumes.mean())

        # Calculate Volume Ratio
        if avg_volume_20 > 0:
            volume_ratio = current_volume / avg_volume_20
        else:
            volume_ratio = 0.0

        # Anomaly Check 1: Volume Flash Flood (Volume >= threshold * average)
        is_volume_flash = volume_ratio >= self.volume_threshold

        # Anomaly Check 2: Volatility Spring (Price > Bollinger Upper Band with Volume >= 200% of average)
        current_upper_band = float(upper_band.iloc[-1])
        if not np.isnan(current_upper_band):
            is_volatility_spring = (current_close > current_upper_band) and (volume_ratio >= 2.0)
        else:
            is_volatility_spring = False

        # Anomaly Check 3: Momentum Surge (Z-score of price return >= 3.0)
        current_return = float(returns.iloc[-1]) if not np.isnan(returns.iloc[-1]) else 0.0
        current_ret_mean = float(ret_mean.iloc[-1]) if not np.isnan(ret_mean.iloc[-1]) else 0.0
        current_ret_std = float(ret_std.iloc[-1]) if not np.isnan(ret_std.iloc[-1]) else 0.0

        if current_ret_std > 0:
            return_zscore = (current_return - current_ret_mean) / current_ret_std
        else:
            return_zscore = 0.0

        is_price_surge = (return_zscore >= 3.0) and (current_return > 0)

        # Anomaly Check 4: Volume-Price Surge (Both volume and return Z-score are elevated)
        is_vp_surge = (volume_ratio >= 3.0) and (return_zscore >= 2.5) and (current_return > 0)

        return {
            'time': current_time,
            'open': current_open,
            'high': current_high,
            'low': current_low,
            'close': current_close,
            'volume': current_volume,
            'avg_volume_20': avg_volume_20,
            'volume_ratio': volume_ratio,
            'upper_band': current_upper_band,
            'is_volume_flash': is_volume_flash,
            'is_volatility_spring': is_volatility_spring,
            'is_price_surge': is_price_surge,
            'is_vp_surge': is_vp_surge,
            'return_zscore': return_zscore,
            'pct_change': current_return * 100
        }

    def analyze_ticker_all_bars(self, df: pd.DataFrame, scan_back_bars=60) -> list:
        """
        Vectorized anomaly calculation for the last scan_back_bars of a ticker DataFrame.
        """
        required_cols = ['Open', 'High', 'Low', 'Close', 'Volume']
        if not all(col in df.columns for col in required_cols):
            return []
        
        df = df.dropna(subset=required_cols)
        if len(df) < 21:
            return []

        # Vectorized calculations for the entire df
        close_series = df['Close']
        volume_series = df['Volume']

        ma20 = close_series.rolling(window=20).mean()
        std20 = close_series.rolling(window=20).std()
        upper_band = ma20 + 2 * std20

        returns = close_series.pct_change()
        ret_mean = returns.rolling(window=20).mean()
        ret_std = returns.rolling(window=20).std()

        # Compute volume baseline (rolling mean of preceding 20 bars, shift by 1)
        avg_volume_20 = volume_series.shift(1).rolling(window=20).mean()

        # We want to scan the last scan_back_bars
        end_idx = len(df)
        start_idx = max(20, end_idx - scan_back_bars) # index 20 is the 21st bar

        results = []
        for i in range(start_idx, end_idx):
            current_time = df.index[i]
            current_close = float(close_series.iloc[i])
            current_open = float(df['Open'].iloc[i])
            current_high = float(df['High'].iloc[i])
            current_low = float(df['Low'].iloc[i])
            current_volume = float(volume_series.iloc[i])

            avg_vol = float(avg_volume_20.iloc[i])
            volume_ratio = current_volume / avg_vol if avg_vol > 0 else 0.0

            is_volume_flash = volume_ratio >= self.volume_threshold

            current_upper_band = float(upper_band.iloc[i])
            is_volatility_spring = False
            if not np.isnan(current_upper_band):
                is_volatility_spring = (current_close > current_upper_band) and (volume_ratio >= 2.0)

            current_return = float(returns.iloc[i]) if not np.isnan(returns.iloc[i]) else 0.0
            curr_ret_mean = float(ret_mean.iloc[i]) if not np.isnan(ret_mean.iloc[i]) else 0.0
            curr_ret_std = float(ret_std.iloc[i]) if not np.isnan(ret_std.iloc[i]) else 0.0

            return_zscore = (current_return - curr_ret_mean) / curr_ret_std if curr_ret_std > 0 else 0.0

            is_price_surge = (return_zscore >= 3.0) and (current_return > 0)
            is_vp_surge = (volume_ratio >= 3.0) and (return_zscore >= 2.5) and (current_return > 0)

            if is_volume_flash or is_volatility_spring or is_price_surge or is_vp_surge:
                results.append({
                    'time': current_time,
                    'open': current_open,
                    'high': current_high,
                    'low': current_low,
                    'close': current_close,
                    'volume': current_volume,
                    'avg_volume_20': avg_vol,
                    'volume_ratio': volume_ratio,
                    'upper_band': current_upper_band,
                    'is_volume_flash': is_volume_flash,
                    'is_volatility_spring': is_volatility_spring,
                    'is_price_surge': is_price_surge,
                    'is_vp_surge': is_vp_surge,
                    'return_zscore': return_zscore,
                    'pct_change': current_return * 100
                })
        return results

    def detect_anomalies(self, raw_data: pd.DataFrame, scan_back_bars=60) -> list:
        """
        Parses raw yfinance multi-index DataFrame and detects anomalies for all tickers over the last scan_back_bars.
        """
        anomalies = []
        if raw_data.empty:
            return anomalies

        if isinstance(raw_data.columns, pd.MultiIndex):
            tickers_in_data = raw_data.columns.levels[0]
            for ticker in tickers_in_data:
                try:
                    ticker_df = raw_data[ticker].dropna(subset=['Close'])
                    results = self.analyze_ticker_all_bars(ticker_df, scan_back_bars=scan_back_bars)
                    for r in results:
                        r['ticker'] = ticker
                        anomalies.append(r)
                except Exception as e:
                    logger.warning(f"Error analyzing {ticker}: {e}")
        else:
            try:
                ticker = self.tickers[0] if self.tickers else "UNKNOWN"
                results = self.analyze_ticker_all_bars(raw_data, scan_back_bars=scan_back_bars)
                for r in results:
                    r['ticker'] = ticker
                    anomalies.append(r)
            except Exception as e:
                logger.warning(f"Error analyzing single ticker: {e}")

        # Sort by time descending (newest first)
        anomalies = sorted(anomalies, key=lambda x: x['time'], reverse=True)
        return anomalies
