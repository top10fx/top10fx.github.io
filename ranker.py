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
    
    url = f"https://api.frankfurter.app/{start_date}..{end_date}"
    params = {"from": BASE_CURRENCY, "to": ",".join(CURRENCIES)}
    
    response = requests.get(url, params=params, timeout=15)
    response.raise_for_status()
    data = response.json()
    
    rates_by_date = data.get("rates", {})
    sorted_dates = sorted(rates_by_date.keys())
    
    if len(sorted_dates) < 5:
        raise ValueError("Not enough historical trading days returned.")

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
            "currency": currency,
            "rate": round(1.0 / latest_val, 4),
            "change_24h": round(pct_change_24h, 2),
            "vs_5d_avg": round(sma_diff_pct, 2),
            "score": round(score, 3)
        })

    ranked = sorted(results, key=lambda x: x["score"], reverse=True)
    top_10_buy = ranked[:10]
    top_10_sell = list(reversed(ranked[-10:]))
    
    payload = {
        "market_date": latest_date,
        "updated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "base_currency": BASE_CURRENCY,
        "top_10_buy": top_10_buy,
        "top_10_sell": top_10_sell
    }
    
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
        
    print(f"Saved data.json successfully for market date {latest_date}")

if __name__ == "__main__":
    get_fx_rankings()
