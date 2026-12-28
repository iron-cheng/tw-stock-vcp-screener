"""
Scorer Module

Calculates a comprehensive score based on Trend Template, VCP characteristics, and volume patterns.
"""

import pandas as pd
from typing import List, Dict

def calculate_score(
    trend_result: dict,
    vcp_result: dict,
    df: pd.DataFrame,
    market_df: pd.DataFrame | None = None,
    disposition_info: dict | None = None,
) -> float:
    """
    Calculate a comprehensive score (0-100) based on trend and VCP results.
    
    Args:
        trend_result: Output from check_trend_template().
        vcp_result: Output from detect_vcp().
        df: The stock's price DataFrame.
        market_df: Optional market index DataFrame for relative strength.
        disposition_info: Optional disposition details if stock is under disposition.
        
    Returns:
        float: Total score from 0 to 100.
    """
    score = 0.0
    
    # 1. Trend Template score (25%)
    trend_score = (trend_result.get('score', 0) / 9.0) * 25.0
    score += trend_score
    
    # 2. VCP quality (25%)
    vcp_score = 0.0
    if vcp_result.get('is_vcp', False):
        vcp_score += 15.0
    if vcp_result.get('num_contractions', 0) >= 3:
        vcp_score += 5.0
    if vcp_result.get('tightness', 100.0) < 8.0:
        vcp_score += 5.0
    score += vcp_score
    
    # 3. Volume decline & Disposition handling (15%)
    vol_score = 0.0
    is_disposed = bool(disposition_info and disposition_info.get("stock_id"))
    
    if len(df) >= 50:
        vol_col = "Volume" if "Volume" in df.columns else "volume"
        recent_20d_avg_volume = df[vol_col].iloc[-20:].mean()
        past_50d_avg_volume = df[vol_col].iloc[-50:].mean()
        
        if past_50d_avg_volume > 0:
            ratio = recent_20d_avg_volume / past_50d_avg_volume
            raw_vol_score = max(0.0, (1.0 - ratio)) * 15.0

            if is_disposed:
                # 處置股量縮因法規限制 (5分/20分撮合與禁當沖)，非純自然供給耗盡
                # 若股價在處置期間抗跌 (收在 20MA 之上且未跌破前波支撐)，視為主力強力鎖碼，給予 15.0 滿分
                c_col = "Close" if "Close" in df.columns else "close"
                sma20 = float(df[c_col].rolling(20).mean().iloc[-1])
                last_c = float(df[c_col].iloc[-1])
                if last_c >= sma20:
                    vol_score = 15.0  # 處置期間高姿態抗跌加分
                else:
                    vol_score = min(raw_vol_score, 7.5)  # 處置走弱則保守計分
            else:
                vol_score = raw_vol_score
    # 出貨日懲罰 (Distribution Day Penalty)：每天扣 2 分，連續出貨額外扣 3 分
    dist_day_count = vcp_result.get("distribution_days", 0)
    consecutive_dist = vcp_result.get("consecutive_distribution", 0)
    dist_penalty = min(dist_day_count * 2.0, 10.0)
    if consecutive_dist >= 2:
        dist_penalty += 3.0
    vol_score = max(0.0, vol_score - dist_penalty)

    score += vol_score
    
    # 4. Distance to pivot (20%)
    dist_score = 0.0
    pivot = float(vcp_result.get('pivot_price', 0.0))
    dist = float(vcp_result.get('distance_to_pivot', float('inf')))
    if pivot > 0 and -8.0 <= dist <= 20.0:
        if 0.0 <= dist <= 2.0:
            dist_score = 20.0
        elif -3.5 <= dist <= 5.0:
            dist_score = 15.0
        elif -8.0 <= dist <= 10.0:
            dist_score = 10.0
        else:
            dist_score = 5.0
    score += dist_score
    
    # 5. Relative strength (15%)
    rs_score = _calculate_relative_strength_score(df, market_df)
    score += rs_score
    
    return min(100.0, max(0.0, score))


def _calculate_relative_strength_score(
    df: pd.DataFrame, market_df: pd.DataFrame | None
) -> float:
    """依對齊日期後的近 50 交易日相對強弱表現計算 RS 評分 (0~15)."""
    rs_score = 7.5  # neutral by default
    if market_df is None or df.empty or market_df.empty:
        return rs_score
    if len(df) < 50 or len(market_df) < 50:
        return rs_score

    s_col = "Close" if "Close" in df.columns else ("close" if "close" in df.columns else df.columns[0])
    m_col = "Close" if "Close" in market_df.columns else ("close" if "close" in market_df.columns else market_df.columns[0])
    s_date_col = "date" if "date" in df.columns else ("Date" if "Date" in df.columns else None)
    m_date_col = "date" if "date" in market_df.columns else ("Date" if "Date" in market_df.columns else None)

    if s_date_col and m_date_col:
        s_aligned = df[[s_date_col, s_col]].copy()
        s_aligned.columns = ["date", "s_close"]
        s_aligned["date"] = s_aligned["date"].astype(str).str[:10]

        m_aligned = market_df[[m_date_col, m_col]].copy()
        m_aligned.columns = ["date", "m_close"]
        m_aligned["date"] = m_aligned["date"].astype(str).str[:10]

        merged = pd.merge(s_aligned, m_aligned, on="date", how="inner").sort_values("date")
        if len(merged) < 20:
            return rs_score
        window = merged.tail(50)
        stock_50d_start = float(window["s_close"].iloc[0])
        stock_current = float(window["s_close"].iloc[-1])
        market_50d_start = float(window["m_close"].iloc[0])
        market_current = float(window["m_close"].iloc[-1])
    else:
        stock_50d_start = float(df[s_col].iloc[-50])
        stock_current = float(df[s_col].iloc[-1])
        market_50d_start = float(market_df[m_col].iloc[-50])
        market_current = float(market_df[m_col].iloc[-1])

    if stock_50d_start <= 0 or market_50d_start <= 0:
        return rs_score

    stock_return = (stock_current - stock_50d_start) / stock_50d_start
    market_return = (market_current - market_50d_start) / market_50d_start

    if stock_return > 0 and market_return > 0:
        rs = stock_return / market_return
        return min(15.0, max(0.0, rs * 7.5))

    # 大盤走弱/下跌時個股逆勢抗跌或上漲，依超額報酬給分
    excess_return = stock_return - market_return
    return min(15.0, max(0.0, 7.5 + excess_return * 30.0))


def rank_results(results: List[Dict]) -> List[Dict]:
    """
    Sort results by score descending and add a 'rank' field.
    
    Args:
        results: List of result dictionaries containing a 'score' key.
        
    Returns:
        List[Dict]: Sorted list of results with rank added.
    """
    sorted_results = sorted(results, key=lambda x: x.get('score', 0), reverse=True)
    
    for i, res in enumerate(sorted_results):
        res['rank'] = i + 1
        
    return sorted_results
