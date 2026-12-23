import json
import requests
from datetime import datetime, timedelta, timezone

SITE_URL = "https://" + "top10fx.github.io"

FX_NAMES = {
    "USD": "US Dollar", "EUR": "Euro", "GBP": "British Pound", "JPY": "Japanese Yen", "AUD": "Australian Dollar",
    "CAD": "Canadian Dollar", "CHF": "Swiss Franc", "NZD": "New Zealand Dollar", "SEK": "Swedish Krona",
    "NOK": "Norwegian Krone", "DKK": "Danish Krone", "SGD": "Singapore Dollar", "HKD": "Hong Kong Dollar",
    "MXN": "Mexican Peso", "ZAR": "South African Rand", "TRY": "Turkish Lira", "BRL": "Brazilian Real",
    "INR": "Indian Rupee", "KRW": "South Korean Won", "PLN": "Polish Zloty", "HUF": "Hungarian Forint",
    "CZK": "Czech Koruna", "ILS": "Israeli Shekel", "THB": "Thai Baht", "MYR": "Malaysian Ringgit",
    "IDR": "Indonesian Rupiah", "PHP": "Philippine Peso"
}

CURRENCIES = list(FX_NAMES.keys())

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

def get_macro_and_sentiment():
    macro = {
        "fear_greed_val": 50,
        "fear_greed_label": "Neutral",
        "global_mcap_t": "—",
        "global_mcap_chg": 0.0,
        "btc_dominance": "—",
        "us_10y_yield": "—",
        "fed_rate": "—"
    }

    # 1. Alternative.me Fear & Greed Index (free, no key)
    try:
        fg_host = "api." + "alternative.me"
        r = requests.get(f"https://{fg_host}/fng/?limit=1", timeout=10)
        if r.ok:
            item = r.json()["data"][0]
            macro["fear_greed_val"] = int(item["value"])
            macro["fear_greed_label"] = item["value_classification"]
    except Exception:
        pass

    # 2. CoinGecko Global Market Cap & BTC Dominance (free, no key)
    try:
        cg_host = "api." + "coingecko.com"
        r = requests.get(f"https://{cg_host}/api/v3/global", headers={"User-Agent": "FX-Crypto-Screener/2.3"}, timeout=10)
        if r.ok:
            g = r.json()["data"]
            mcap_usd = g["total_market_cap"]["usd"]
            macro["global_mcap_t"] = round(mcap_usd / 1e12, 2)
            macro["global_mcap_chg"] = round(g["market_cap_change_percentage_24h_usd"], 2)
            macro["btc_dominance"] = round(g["market_cap_percentage"]["btc"], 1)
    except Exception:
        pass

    # 3. Federal Reserve (FRED) US 10-Year Yield & Fed Funds Rate (free public CSV, no key)
    fred_host = "fred." + "stlouisfed.org"
    for series, key in [("DGS10", "us_10y_yield"), ("DFF", "fed_rate")]:
        try:
            r = requests.get(f"https://{fred_host}/graph/fredgraph.csv?id={series}", timeout=10)
            if r.ok:
                lines = [ln.strip() for ln in r.text.strip().splitlines() if ln.strip() and not ln.endswith(".")]
                if len(lines) > 1:
                    val = float(lines[-1].split(",")[1])
                    macro[key] = round(val, 2)
        except Exception:
            pass

    return macro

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

            display_rate = round(1.0 / latest_val, 4)
            sparkline = [round(x, 6) for x in history_vals[-7:]]

            results.append({
                "pair": f"{currency}/{base}",
                "symbol": currency,
                "name": FX_NAMES.get(currency, currency),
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
    headers = {"User-Agent": "FX-Crypto-Screener/2.3"}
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

def build_ssr_sparkline(points, is_pos):
    if not points or len(points) < 2:
        return "—"
    w, h, pad = 68, 22, 2
    mn, mx = min(points), max(points)
    rng = (mx - mn) or 1.0
    coords = " ".join(
        f"{pad + (i / (len(points) - 1)) * (w - pad * 2):.1f},{h - pad - ((p - mn) / rng) * (h - pad * 2):.1f}"
        for i, p in enumerate(points)
    )
    stroke = "#10b981" if is_pos else "#ef4444"
    return f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}"><polyline fill="none" stroke="{stroke}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" points="{coords}"/></svg>'

def build_ssr_rows(items, is_buy):
    rows = []
    for idx, item in enumerate(items, 1):
        rank_cls = f"rank-{idx}" if idx <= 3 else ""
        ch_cls = "pos" if item["change_24h"] >= 0 else "neg"
        tr_cls = "pos" if item["trend_7d"] >= 0 else "neg"
        rsi = item.get("rsi", 50)
        rsi_cls = "rsi-hot" if rsi >= 65 else ("rsi-cold" if rsi <= 35 else "")
        badge_cls = "badge-buy" if is_buy else "badge-sell"
        spark = build_ssr_sparkline(item.get("sparkline", []), item["score"] >= 0)
        rows.append(
            f'<tr><td><span class="rank-num {rank_cls}">{idx}</span></td>'
            f'<td><span class="pair-name">{item["pair"]}</span><span class="curr-sub">{item["name"]}</span></td>'
            f'<td class="rate-val">{item["rate"]:.4f}</td>'
            f'<td class="{ch_cls}">{item["change_24h"]:+.2f}%</td>'
            f'<td class="{tr_cls}">{item["trend_7d"]:+.2f}%</td>'
            f'<td><span class="rsi-pill {rsi_cls}">{rsi}</span></td>'
            f'<td>{spark}</td>'
            f'<td><span class="score-badge {badge_cls}">{item["score"]:+.2f}</span></td></tr>'
        )
    return "\n".join(rows)

def generate_seo_and_ai_files(payload):
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fx_usd = payload["fx"]["USD"]
    fx_gbp = payload["fx"]["GBP"]
    cr_usd = payload["crypto"]["USD"]
    m = payload["macro"]

    top_buy = fx_usd["top_10_buy"][0]
    top_sell = fx_usd["top_10_sell"][0]
    cr_buy = cr_usd["top_10_buy"][0]
    cr_sell = cr_usd["top_10_sell"][0]

    try:
        with open("affiliates.json", "r", encoding="utf-8") as af:
            aff_json = json.dumps(json.load(af))
    except Exception:
        aff_json = '{"fx":[],"crypto":[]}'
    with open("template.html", "r", encoding="utf-8") as f:
        html = f.read()

    fg_color = "var(--green)" if m["fear_greed_val"] >= 60 else ("var(--red)" if m["fear_greed_val"] <= 40 else "var(--accent)")
    mcap_cls = "pos" if m["global_mcap_chg"] >= 0 else "neg"
    macro_html = f"""
      <div class="macro-card">
        <div class="macro-top"><span>Market Sentiment</span><span>Fear &amp; Greed</span></div>
        <div class="macro-main"><span style="color:{fg_color}">{m['fear_greed_val']}/100</span><span class="rsi-pill">{m['fear_greed_label']}</span></div>
        <div class="macro-sub">Contrarian retail &amp; crypto sentiment</div>
      </div>
      <div class="macro-card">
        <div class="macro-top"><span>Global Crypto Cap</span><span>24h Vol</span></div>
        <div class="macro-main"><span>${m['global_mcap_t']}T</span><span class="{mcap_cls}" style="font-size:0.85rem;">{m['global_mcap_chg']:+.2f}%</span></div>
        <div class="macro-sub">BTC Dominance: <strong>{m['btc_dominance']}%</strong></div>
      </div>
      <div class="macro-card">
        <div class="macro-top"><span>US 10Y Treasury</span><span>Macro Yield</span></div>
        <div class="macro-main"><span>{m['us_10y_yield']}%</span><span class="rsi-pill">Fed: {m['fed_rate']}%</span></div>
        <div class="macro-sub">Key driver of USD &amp; GBP FX trends</div>
      </div>
    """

    highlights_html = f"""
      <div class="stat-card">
        <div class="stat-label">#1 Strongest Buy (FX &bull; USD)</div>
        <div class="stat-value"><span>{top_buy['pair']} <small style="font-size:0.78rem;color:var(--muted);font-weight:500;">({top_buy['name']})</small></span><span class="score-badge badge-buy">{top_buy['score']:+.2f}</span></div>
      </div>
      <div class="stat-card">
        <div class="stat-label">#1 Strongest Sell (FX &bull; USD)</div>
        <div class="stat-value"><span>{top_sell['pair']} <small style="font-size:0.78rem;color:var(--muted);font-weight:500;">({top_sell['name']})</small></span><span class="score-badge badge-sell">{top_sell['score']:+.2f}</span></div>
      </div>
      <div class="stat-card">
        <div class="stat-label">GBP / USD Reference Rate</div>
        <div class="stat-value"><span>&pound;1 = ${1 / payload['usd_to_gbp']:.4f}</span><span style="font-size:0.8rem;color:var(--muted);font-weight:600;">$1 = &pound;{payload['usd_to_gbp']}</span></div>
      </div>
    """

    summary_text = (
        f"Updated at {payload['updated_utc']} (ECB market date {payload['market_date']}), market sentiment sits at {m['fear_greed_val']}/100 ({m['fear_greed_label']}), "
        f"with the US 10-Year Treasury yield at {m['us_10y_yield']}% and global crypto market cap at ${m['global_mcap_t']}T (BTC dominance {m['btc_dominance']}%). "
        f"The strongest bullish fiat currency is {top_buy['pair']} ({top_buy['name']}, 24h {top_buy['change_24h']:+.2f}%, RSI {top_buy['rsi']}), while the strongest bearish currency is "
        f"{top_sell['pair']} ({top_sell['name']}, 24h {top_sell['change_24h']:+.2f}%, RSI {top_sell['rsi']}). "
        f"In cryptocurrency markets, {cr_buy['pair']} ({cr_buy['name']}, {cr_buy['change_24h']:+.2f}% 24h) leads bullish momentum and "
        f"{cr_sell['pair']} ({cr_sell['name']}, {cr_sell['change_24h']:+.2f}% 24h) leads bearish momentum."
    )

    html = (
        html.replace("{{SITE_URL}}", SITE_URL)
            .replace("{{ISO_UPDATED}}", now_iso)
            .replace("{{MARKET_DATE}}", payload["market_date"])
            .replace("{{UPDATED_UTC}}", payload["updated_utc"])
            .replace("{{SSR_MACRO}}", macro_html)
            .replace("{{SSR_HIGHLIGHTS}}", highlights_html)
            .replace("{{SSR_BUY_ROWS}}", build_ssr_rows(fx_usd["top_10_buy"], True))
            .replace("{{SSR_SELL_ROWS}}", build_ssr_rows(fx_usd["top_10_sell"], False))
            .replace("{{SSR_SUMMARY_TEXT}}", summary_text).replace("{{SSR_DATA_JSON}}", json.dumps(payload)).replace("{{SSR_AFFILIATES_JSON}}", aff_json)
    )
    with open("index.html", "w", encoding="utf-8") as f:
        f.write(html)

    llms_lines = [
        "# Top 10 Currencies & Crypto to Buy and Sell Today",
        f"> Live hourly technical momentum & macro screener ({SITE_URL}/) updated at {payload['updated_utc']} (FX data date: {payload['market_date']}).",
        "",
        "## Global Macro & Market Sentiment Pulse",
        f"- Market Fear & Greed Index: {m['fear_greed_val']}/100 ({m['fear_greed_label']})",
        f"- Global Crypto Market Cap: ${m['global_mcap_t']}T ({m['global_mcap_chg']:+.2f}% 24h) | BTC Dominance: {m['btc_dominance']}%",
        f"- US 10-Year Treasury Yield: {m['us_10y_yield']}% | US Fed Funds Rate: {m['fed_rate']}%",
        "",
        "## Top 10 Fiat Currencies to Buy Today (vs USD)",
        *[f"{i}. {x['pair']} ({x['name']}): Rate {x['rate']} | 24h {x['change_24h']:+.2f}% | vs 5d Avg {x['trend_7d']:+.2f}% | RSI {x['rsi']} | Score {x['score']:+.2f}" for i, x in enumerate(fx_usd["top_10_buy"], 1)],
        "",
        "## Top 10 Fiat Currencies to Sell Today (vs USD)",
        *[f"{i}. {x['pair']} ({x['name']}): Rate {x['rate']} | 24h {x['change_24h']:+.2f}% | vs 5d Avg {x['trend_7d']:+.2f}% | RSI {x['rsi']} | Score {x['score']:+.2f}" for i, x in enumerate(fx_usd["top_10_sell"], 1)],
        "",
        "## Top 10 Fiat Currencies to Buy Today (vs GBP)",
        *[f"{i}. {x['pair']} ({x['name']}): Rate {x['rate']} | 24h {x['change_24h']:+.2f}% | Score {x['score']:+.2f}" for i, x in enumerate(fx_gbp["top_10_buy"], 1)],
        "",
        "## Top 10 Cryptocurrencies to Buy Today (USD)",
        *[f"{i}. {x['pair']} ({x['name']}): Price ${x['rate']} | 24h {x['change_24h']:+.2f}% | 7d {x['trend_7d']:+.2f}% | RSI {x['rsi']} | Score {x['score']:+.2f}" for i, x in enumerate(cr_usd["top_10_buy"], 1)],
        "",
        "## Top 10 Cryptocurrencies to Sell Today (USD)",
        *[f"{i}. {x['pair']} ({x['name']}): Price ${x['rate']} | 24h {x['change_24h']:+.2f}% | 7d {x['trend_7d']:+.2f}% | RSI {x['rsi']} | Score {x['score']:+.2f}" for i, x in enumerate(cr_usd["top_10_sell"], 1)],
        "",
        f"## Machine-Readable Feeds\n- JSON API: {SITE_URL}/data.json\n- RSS Feed: {SITE_URL}/feed.xml\n- Embeddable Widget: {SITE_URL}/widget.html\n- Web Dashboard: {SITE_URL}/"
    ]
    with open("llms.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(llms_lines))

    sitemap = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://sitemaps.org">
  <url>
    <loc>{SITE_URL}/</loc>
    <lastmod>{now_iso}</lastmod>
    <changefreq>hourly</changefreq>
    <priority>1.0</priority>
  </url>
  <url>
    <loc>{SITE_URL}/llms.txt</loc>
    <lastmod>{now_iso}</lastmod>
    <changefreq>hourly</changefreq>
    <priority>0.8</priority>
  </url>
  <url>
    <loc>{SITE_URL}/feed.xml</loc>
    <lastmod>{now_iso}</lastmod>
    <changefreq>hourly</changefreq>
    <priority>0.7</priority>
  </url>
</urlset>"""
    with open("sitemap.xml", "w", encoding="utf-8") as f:
        f.write(sitemap)

    robots = f"""User-agent: *
Allow: /

User-agent: GPTBot
Allow: /

User-agent: OAI-SearchBot
Allow: /

User-agent: PerplexityBot
Allow: /

User-agent: ClaudeBot
Allow: /

User-agent: Google-Extended
Allow: /

Sitemap: {SITE_URL}/sitemap.xml
"""
    with open("robots.txt", "w", encoding="utf-8") as f:
        f.write(robots)

def generate_rss_feed(payload):
    now_rfc = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000")
    fx_buy = payload["fx"]["USD"]["top_10_buy"][:5]
    fx_sell = payload["fx"]["USD"]["top_10_sell"][:5]
    cr_buy = payload["crypto"]["USD"]["top_10_buy"][:5]
    buy_str = ", ".join([f"{x['pair']} ({x['change_24h']:+.2f}%)" for x in fx_buy])
    sell_str = ", ".join([f"{x['pair']} ({x['change_24h']:+.2f}%)" for x in fx_sell])
    cr_str = ", ".join([f"{x['pair']} ({x['change_24h']:+.2f}%)" for x in cr_buy])

    rss = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Top 10 Currencies &amp; Crypto Momentum Screener</title>
    <link>{SITE_URL}/</link>
    <description>Hourly automated Top 10 Buy and Sell rankings for Fiat FX (USD &amp; GBP) and Cryptocurrencies.</description>
    <lastBuildDate>{now_rfc}</lastBuildDate>
    <item>
      <title>Hourly FX &amp; Crypto Rankings — {payload['updated_utc']}</title>
      <link>{SITE_URL}/</link>
      <guid isPermaLink="false">{SITE_URL}/#{payload['updated_utc'].replace(' ', '_')}</guid>
      <pubDate>{now_rfc}</pubDate>
      <description>Top FX Buy: {buy_str} | Top FX Sell: {sell_str} | Top Crypto Buy: {cr_str}</description>
    </item>
  </channel>
</rss>"""
    with open("feed.xml", "w", encoding="utf-8") as f:
        f.write(rss)

def main():
    macro_data = get_macro_and_sentiment()
    fx_date, usd_to_gbp, fx_data = get_fx_rankings()
    crypto_data = get_crypto_rankings(usd_to_gbp)

    payload = {
        "market_date": fx_date,
        "updated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "usd_to_gbp": round(usd_to_gbp, 4),
        "macro": macro_data,
        "fx": fx_data,
        "crypto": crypto_data
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    generate_seo_and_ai_files(payload)
    generate_rss_feed(payload)
    print(f"Generated full Macro + FX + Crypto + SEO suite ({payload['updated_utc']})")

if __name__ == "__main__":
    main()


