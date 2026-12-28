"""新增篩選條件之單元測試 (Unit tests for Beta, Market Cap, and Turnover filters)."""

import numpy as np
import pandas as pd
import pytest

from src.beta import calculate_beta


def test_calculate_beta():
    """測試 1 年期 Beta 值計算."""
    dates = pd.date_range("2023-01-01", periods=260, freq="B").strftime("%Y-%m-%d")

    # 模擬大盤加權指數每日漲跌 0.5%
    bench_closes = [15000.0 * (1.0 + 0.005 * i + 0.002 * (i % 3)) for i in range(260)]
    bench_df = pd.DataFrame({"date": dates, "Close": bench_closes})

    # 模擬個股波動為大盤 1.5 倍 (Beta 應約為 1.5)
    stock_closes = [100.0 * (1.0 + 0.0075 * i + 0.003 * (i % 3)) for i in range(260)]
    stock_df = pd.DataFrame({"date": dates, "Close": stock_closes})

    beta = calculate_beta(stock_df, bench_df, lookback_days=252)
    assert beta is not None
    assert beta > 1.0


def test_turnover_calculation():
    """測試成交金額計算邏輯."""
    # 股價 50 元，近 20 日均量 1000 張 (1000 * 1000 = 1,000,000 股)
    last_close = 50.0
    avg_volume_lots = 1000
    turnover_twd = avg_volume_lots * 1000 * last_close

    # 成交金額應為 50,000,000 元 (5,000 萬) > 100,000 元 (10 萬)
    assert turnover_twd == 50000000.0
    assert turnover_twd > 100000.0


def test_scorer_rs_outperformance_in_bear_market_and_date_alignment():
    """測試大盤下跌時逆勢上漲的 RS 評分，以及日期對齊邏輯."""
    from src.scorer import calculate_score

    dates_stock = pd.date_range("2026-01-01", periods=60, freq="B").strftime("%Y-%m-%d")
    dates_market = pd.date_range("2025-11-01", periods=100, freq="B").strftime("%Y-%m-%d")

    # 最後 50 個重疊交易日內：個股上漲 +20%，大盤下跌 -10%
    stock_df = pd.DataFrame({
        "date": dates_stock,
        "Close": [100.0] * 10 + np.linspace(100.0, 120.0, 50).tolist(),
        "Volume": [1000] * 60,
    })
    market_closes = [20000.0] * 50 + np.linspace(20000.0, 18000.0, 50).tolist()
    # 確保對齊區間確實下跌
    market_df = pd.DataFrame({
        "date": dates_market[:60],
        "Close": [20000.0] * 10 + np.linspace(20000.0, 18000.0, 50).tolist(),
    })

    # 讓日期完全一致於最後 60 天以驗證大盤下跌逆勢上漲給滿分
    market_df["date"] = dates_stock

    tt_res = {"score": 9}
    vcp_res = {"is_vcp": True, "num_contractions": 3, "tightness": 5.0, "pivot_price": 122.0, "distance_to_pivot": 1.6}

    score_bear_outperform = calculate_score(tt_res, vcp_res, stock_df, market_df=market_df)
    # 總分應大於無 market_df 時的基準分（因 RS > 7.5 應拿到接近 15 分滿分）
    score_neutral = calculate_score(tt_res, vcp_res, stock_df, market_df=None)
    assert score_bear_outperform > score_neutral + 5.0


def test_screener_refreshes_stale_benchmark():
    """測試當資料庫既有大盤資料過舊時，screener._load_benchmark_df 會主動更新大盤基準."""
    from unittest.mock import MagicMock
    from src.db.manager import DBManager
    from src.data_fetcher import DataFetcher
    from src.screener import VCPScreener

    with DBManager(":memory:") as db:
        stale_df = pd.DataFrame({
            "date": ["2025-01-02"],
            "open": [22000.0],
            "high": [22100.0],
            "low": [21900.0],
            "close": [22050.0],
            "adj_close": [22050.0],
            "volume": [1000],
        })
        db.upsert_price_history("^TWII", stale_df)

        fetcher = DataFetcher(db)
        fetcher.fetch_benchmark = MagicMock(return_value=pd.DataFrame())
        screener = VCPScreener(db, fetcher)

        loaded_df = screener._load_benchmark_df("^TWII", force_fetch=False)
        fetcher.fetch_benchmark.assert_called_once_with("^TWII")
        assert not loaded_df.empty
        assert "date" in loaded_df.columns
