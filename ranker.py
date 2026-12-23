import json
import requests
from datetime import datetime, timedelta, timezone

CURRENCIES = [
    "USD", "EUR", "GBP", "JPY", "AUD", "CAD", "CHF", "NZD", "SEK", "NOK", "DKK",
    "SGD", "HKD", "MXN", "ZAR", "TRY", "BRL", "INR", "KRW", "PLN", "HUF",
    "CZK", "ILS", "THB", "MYR", "IDR", "PHP"
]

def calc_rsi(prices, period=14):
    if len(prices) < 3:
        return 50.0
    deltas = [prices[i] - prices[i - 1] for i in range(1, len(prices))]
    window = deltas[-period:] if len(deltas) >= period else deltas
    gains = [d for d in window if d > 0]
    losses = [-d for d in window if d < 0]
    avg_gain = sum(gains) / len(window)
    avg_loss = sum(losses) / len(window)
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 1)

def get_fx_rankings():
    end_date = datetime.now(timezone.utc).date()
    start_date = end_date - timedelta(days=22)

    fx_host = "api." + "frankfurter.app"
    url = f"https://{fx_host}/{start_date}..{end_date}"
    params = {"from": "USD", "to": ",".join([c for c in CURRENCIES if c != "USD"])}

    response = requests.get(url, params=params, timeout=15)
    response.raise_for_status()
    data = response.json()

    rates_by_date = data.get("rates", {})
    sorted_dates = sorted(rates_by_date.keys())
    if len(sorted_dates) < 5:
        raise ValueError("Not enough historical FX trading days returned.")

    latest_date = sorted_dates[-1]
    usd_to_gbp = rates_by_date[latest_date]["GBP"]
    output = {}

    for base in ["USD", "GBP"]:
        results = []
        for currency in CURRENCIES:
            if currency == base:
                continue

            history_vals = []
            for d in sorted_dates:
                day_rates = rates_by_date[d]
                usd_to_curr = 1.0 if currency == "USD" else day_rates.get(currency)
                usd_to_base = 1.0 if base == "USD" else day_rates.get(base)
                if usd_to_curr and usd_to_base:
                    # Value of 1 unit of `currency` priced in `base` (higher = currency strengthening vs base)
                    history_vals.append(usd_to_base / usd_to_curr)

            if len(history_vals) < 5:
                continue

            latest_val = history_vals[-1]
            prev_val = history_vals[-2]
            sma_5 = sum(history_vals[-5:]) / 5.0

            pct_change_24h = ((latest_val - prev_val) / prev_val) * 100
            sma_diff_pct = ((latest_val - sma_5) / sma_5) * 100
            score = (0.6 * pct_change_24h) + (0.4 * sma_diff_pct)
            rsi = calc_rsi(history_vals)

            # Standard FX quote: 1 BASE = X CURRENCY
            display_rate = round(1.0 / latest_val, 4)
            sparkline = [round(x, 6) for x in history_vals[-7:]]

            results.append({
                "pair": f"{currency}/{base}",
                "symbol": currency,
                "name": currency,
                "rate": display_rate,
                "change_24h": round(pct_change_24h, 2),
                "trend_7d": round(sma_diff_pct, 2),
                "rsi": rsi,
                "sparkline": sparkline,
                "score": round(score, 3)
            })

        ranked = sorted(results, key=lambda x: x["score"], reverse=True)
        output[base] = {
            "top_10_buy": ranked[:10],
            "top_10_sell": list(reversed(ranked[-10:]))
        }

    return latest_date, usd_to_gbp, output

def get_crypto_rankings(usd_to_gbp):
    cg_host = "api." + "coingecko.com"
    url = f"https://{cg_host}/api/v3/coins/markets"
    params = {
        "vs_currency": "usd",
        "order": "market_cap_desc",
        "per_page": 40,
        "page": 1,
        "sparkline": "true",
        "price_change_percentage": "24h,7d"
    }
    headers = {"User-Agent": "FX-Crypto-Screener/2.0"}
    response = requests.get(url, params=params, headers=headers, timeout=15)
    response.raise_for_status()
    coins = response.json()

    stablecoins = {"usdt", "usdc", "dai", "fdusd", "tusd", "usde", "pyusd", "usdd", "frax", "bsc-usd"}
    usd_results = []
    gbp_results = []

    for c in coins:
        sym = c.get("symbol", "").lower()
        if sym in stablecoins:
            continue
        ch_24h = c.get("price_change_percentage_24h")
        ch_7d = c.get("price_change_percentage_7d_in_currency")
        price_usd = c.get("current_price")
        if ch_24h is None or ch_7d is None or price_usd is None:
            continue

        spark_raw = c.get("sparkline_in_7d", {}).get("price", [])
        # Downsample ~168 hourly points to 14 clean points for fast SVG rendering
        step = max(1, len(spark_raw) // 14)
        spark_usd = [round(p, 6) for p in spark_raw[::step]] if spark_raw else []
        rsi = calc_rsi(spark_usd) if len(spark_usd) >= 4 else 50.0
        score = round((0.6 * ch_24h) + (0.4 * ch_7d), 2)

        usd_results.append({
            "pair": f"{sym.upper()}/USD",
            "symbol": sym.upper(),
            "name": c.get("name", sym.upper()),
            "rate": round(price_usd, 4) if price_usd >= 1 else round(price_usd, 6),
            "change_24h": round(ch_24h, 2),
            "trend_7d": round(ch_7d, 2),
            "rsi": rsi,
            "sparkline": spark_usd,
            "score": score
        })

        price_gbp = price_usd * usd_to_gbp
        spark_gbp = [round(p * usd_to_gbp, 6) for p in spark_usd]
        gbp_results.append({
            "pair": f"{sym.upper()}/GBP",
            "symbol": sym.upper(),
            "name": c.get("name", sym.upper()),
            "rate": round(price_gbp, 4) if price_gbp >= 1 else round(price_gbp, 6),
            "change_24h": round(ch_24h, 2),
            "trend_7d": round(ch_7d, 2),
            "rsi": rsi,
            "sparkline": spark_gbp,
            "score": score
        })

    ranked_usd = sorted(usd_results, key=lambda x: x["score"], reverse=True)
    ranked_gbp = sorted(gbp_results, key=lambda x: x["score"], reverse=True)

    return {
        "USD": {"top_10_buy": ranked_usd[:10], "top_10_sell": list(reversed(ranked_usd[-10:]))},
        "GBP": {"top_10_buy": ranked_gbp[:10], "top_10_sell": list(reversed(ranked_gbp[-10:]))}
    }

def main():
    fx_date, usd_to_gbp, fx_data = get_fx_rankings()
    crypto_data = get_crypto_rankings(usd_to_gbp)

    payload = {
        "market_date": fx_date,
        "updated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "usd_to_gbp": round(usd_to_gbp, 4),
        "fx": fx_data,
        "crypto": crypto_data
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    print(f"Saved Pro FX + Crypto (USD & GBP) data.json successfully ({payload['updated_utc']})")

if __name__ == "__main__":
    main()
