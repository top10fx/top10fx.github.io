import json
import requests
from datetime import datetime, timedelta, timezone

BASE_CURRENCY = "USD"
CURRENCIES = [
    "EUR", "GBP", "JPY", "AUD", "CAD", "CHF", "NZD", "SEK", "NOK", "DKK",
    "SGD", "HKD", "MXN", "ZAR", "TRY", "BRL", "INR", "KRW", "PLN", "HUF",
    "CZK", "ILS", "THB", "MYR", "IDR", "PHP"
]

def get_fx_rankings():
    end_date = datetime.now(timezone.utc).date()
    start_date = end_date - timedelta(days=10)
    
    url = f"https://frankfurter.app{start_date}..{end_date}"
    params = {"from": BASE_CURRENCY, "to": ",".join(CURRENCIES)}
    
    response = requests.get(url, params=params, timeout=15)
    response.raise_for_status()
    data = response.json()
    
    rates_by_date = data.get("rates", {})
    sorted_dates = sorted(rates_by_date.keys())
    if len(sorted_dates) < 5:
        raise ValueError("Not enough historical FX trading days returned.")

    latest_date = sorted_dates[-1]
    results = []
    
    for currency in CURRENCIES:
        history = [rates_by_date[d][currency] for d in sorted_dates if currency in rates_by_date[d]]
        if len(history) < 5:
            continue
            
        latest_val = 1.0 / history[-1]
        prev_val = 1.0 / history[-2]
        sma_5 = sum(1.0 / x for x in history[-5:]) / 5.0
        
        pct_change_24h = ((latest_val - prev_val) / prev_val) * 100
        sma_diff_pct = ((latest_val - sma_5) / sma_5) * 100
        score = (0.6 * pct_change_24h) + (0.4 * sma_diff_pct)
        
        results.append({
            "pair": f"{currency}/{BASE_CURRENCY}",
            "symbol": currency,
            "name": currency,
            "rate": round(1.0 / latest_val, 4),
            "change_24h": round(pct_change_24h, 2),
            "trend_7d": round(sma_diff_pct, 2),
            "score": round(score, 3)
        })

    ranked = sorted(results, key=lambda x: x["score"], reverse=True)
    return latest_date, ranked[:10], list(reversed(ranked[-10:]))

def get_crypto_rankings():
    # Fetch top 40 cryptocurrencies by market cap from CoinGecko (free, no key needed)
    url = "https://coingecko.com"
    params = {
        "vs_currency": "usd",
        "order": "market_cap_desc",
        "per_page": 40,
        "page": 1,
        "sparkline": "false",
        "price_change_percentage": "24h,7d"
    }
    headers = {"User-Agent": "FX-Crypto-Screener/1.0"}
    response = requests.get(url, params=params, headers=headers, timeout=15)
    response.raise_for_status()
    coins = response.json()

    # Exclude stablecoins so only tradable directional coins appear
    stablecoins = {"usdt", "usdc", "dai", "fdusd", "tusd", "usde", "pyusd", "usdd", "frax", "bsc-usd"}
    results = []

    for c in coins:
        sym = c.get("symbol", "").lower()
        if sym in stablecoins:
            continue
        ch_24h = c.get("price_change_percentage_24h")
        ch_7d = c.get("price_change_percentage_7d_in_currency")
        price = c.get("current_price")
        if ch_24h is None or ch_7d is None or price is None:
            continue

        # Composite Crypto Momentum Score (60% 24h momentum + 40% 7d momentum)
        score = (0.6 * ch_24h) + (0.4 * ch_7d)
        results.append({
            "pair": f"{sym.upper()}/USD",
            "symbol": sym.upper(),
            "name": c.get("name", sym.upper()),
            "rate": round(price, 4) if price >= 1 else round(price, 6),
            "change_24h": round(ch_24h, 2),
            "trend_7d": round(ch_7d, 2),
            "score": round(score, 2)
        })

    ranked = sorted(results, key=lambda x: x["score"], reverse=True)
    return ranked[:10], list(reversed(ranked[-10:]))

def main():
    fx_date, fx_buy, fx_sell = get_fx_rankings()
    crypto_buy, crypto_sell = get_crypto_rankings()

    payload = {
        "market_date": fx_date,
        "updated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "fx": {
            "top_10_buy": fx_buy,
            "top_10_sell": fx_sell
        },
        "crypto": {
            "top_10_buy": crypto_buy,
            "top_10_sell": crypto_sell
        }
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    print(f"Saved FX + Crypto data.json successfully ({payload['updated_utc']})")

if __name__ == "__main__":
    main()

