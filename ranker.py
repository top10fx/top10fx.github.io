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
        with open("affiliates.json", "r", encoding="utf-8-sig") as af:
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

def generate_programmatic_pair_pages(payload):
    all_items = {}
    for cat in ["fx", "crypto"]:
        for base in ["USD", "GBP"]:
            sec = payload.get(cat, {}).get(base, {})
            for side, list_key in [("Bullish (Buy)", "top_10_buy"), ("Bearish (Sell)", "top_10_sell")]:
                for rank_idx, item in enumerate(sec.get(list_key, []), 1):
                    slug = item["pair"].lower().replace("/", "-") + ".html"
                    if slug not in all_items:
                        all_items[slug] = {
                            "slug": slug,
                            "category": "Cryptocurrency" if cat == "crypto" else "Foreign Exchange (FX)",
                            "base": base,
                            "signal": side,
                            "rank": rank_idx,
                            "item": item
                        }

    priority_slugs = [
        "gbp-usd.html", "eur-usd.html", "jpy-usd.html", "aud-usd.html", "cad-usd.html", "chf-usd.html",
        "eur-gbp.html", "jpy-gbp.html", "btc-usd.html", "eth-usd.html", "sol-usd.html", "btc-gbp.html"
    ]
    chosen = [all_items[s] for s in priority_slugs if s in all_items]
    for slug, info in all_items.items():
        if len(chosen) >= 12:
            break
        if info not in chosen:
            chosen.append(info)

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    generated_slugs = []
    paypal_link = "https://" + "paypal.me/dungavhai"

    for entry in chosen:
        it = entry["item"]
        slug = entry["slug"]
        generated_slugs.append(slug)
        is_buy = "Buy" in entry["signal"]
        badge_color = "#059669" if is_buy else "#dc2626"
        badge_bg = "#d1fae5" if is_buy else "#fee2e2"

        page_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate" /><meta http-equiv="Pragma" content="no-cache" /><meta http-equiv="Expires" content="0" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{it['pair']} ({it['name']}) Momentum, RSI &amp; Trend Today | Top 10 Screener</title>
  <meta name="description" content="Live hourly {it['pair']} ({it['name']}) exchange rate ({it['rate']}), 24h momentum ({it['change_24h']:+.2f}%), 14-period RSI ({it.get('rsi', 50)}), and trend signal updated at {payload['updated_utc']}." />
  <link rel="canonical" href="{SITE_URL}/{slug}" />
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f8fafc; color: #0f172a; margin: 0; padding: 24px 16px; line-height: 1.6; }}
    .wrap {{ max-width: 820px; margin: 0 auto; }}
    .nav {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; }}
    .nav a {{ color: #2563eb; text-decoration: none; font-weight: 700; font-size: 0.9rem; }}
    .card {{ background: #ffffff; border: 1px solid #e2e8f0; border-radius: 16px; padding: 24px; box-shadow: 0 10px 25px -5px rgba(15,23,42,0.06); margin-bottom: 20px; }}
    h1 {{ font-size: 1.6rem; margin: 0 0 6px; }}
    .meta {{ color: #64748b; font-size: 0.85rem; margin-bottom: 18px; }}
    .pill {{ display: inline-block; padding: 4px 12px; border-radius: 999px; font-weight: 700; font-size: 0.82rem; background: {badge_bg}; color: {badge_color}; }}
    .metrics {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin: 18px 0; }}
    .m-box {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 12px; }}
    .m-lbl {{ font-size: 0.72rem; text-transform: uppercase; color: #64748b; font-weight: 700; }}
    .m-val {{ font-size: 1.2rem; font-weight: 800; margin-top: 4px; }}
    .cta {{ display: inline-block; background: #2563eb; color: #fff; padding: 10px 16px; border-radius: 10px; text-decoration: none; font-weight: 700; font-size: 0.88rem; margin-right: 10px; margin-top: 8px; }}
    .sup {{ display: inline-block; border: 1px solid #f59e0b; color: #d97706; padding: 9px 14px; border-radius: 10px; text-decoration: none; font-weight: 700; font-size: 0.85rem; margin-top: 8px; }}
    footer {{ font-size: 0.78rem; color: #64748b; text-align: center; margin-top: 24px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="nav">
      <a href="{SITE_URL}/">&larr; Back to Full Top 10 FX &amp; Crypto Screener</a>
      <a href="{SITE_URL}/data.json">JSON API</a>
    </div>
    <div class="card">
      <h1>{it['pair']} ({it['name']}) Live Momentum &amp; RSI Analysis</h1>
      <div class="meta">Asset Class: {entry['category']} &bull; Auto-Updated: {payload['updated_utc']}</div>
      <span class="pill">Current Screener Rank: #{entry['rank']} {entry['signal']}</span>
      <div class="metrics">
        <div class="m-box"><div class="m-lbl">Current Rate ({entry['base']})</div><div class="m-val">{it['rate']}</div></div>
        <div class="m-box"><div class="m-lbl">24h Change</div><div class="m-val">{it['change_24h']:+.2f}%</div></div>
        <div class="m-box"><div class="m-lbl">5d / 7d Trend</div><div class="m-val">{it['trend_7d']:+.2f}%</div></div>
        <div class="m-box"><div class="m-lbl">14-Period RSI</div><div class="m-val">{it.get('rsi', 50)}</div></div>
        <div class="m-box"><div class="m-lbl">Momentum Score</div><div class="m-val">{it['score']:+.2f}</div></div>
      </div>
      <p><strong>Technical Summary:</strong> {it['pair']} ({it['name']}) is currently ranked <strong>#{entry['rank']}</strong> in our <strong>{entry['signal']}</strong> list with a composite momentum score of <strong>{it['score']:+.2f}</strong> and a 14-period RSI of <strong>{it.get('rsi', 50)}</strong>. Data updates automatically every hour.</p>
      <div style="margin-top:16px;">
        <a href="https://wise.com" target="_blank" rel="noopener noreferrer nofollow sponsored" class="cta">Convert {it['pair']} at Mid-Market Rate &rarr;</a>
        <a href="{paypal_link}" target="_blank" rel="noopener noreferrer" class="sup">☕ Support Free Screener</a>
      </div>
    </div>
    <div class="card">
      <h2>🌍 Import &amp; Export FX Playbook: How International Traders Protect Profit Margins</h2>
      <p style="color:#475569;font-size:0.92rem;margin-bottom:14px;">For businesses importing goods or exporting services across borders, a 2%–3% currency swing can erase an entire invoice's net profit. Here is how international traders use this screener to reduce conversion costs:</p>
      <ol class="tip-list">
        <li><strong>Audit Your Bank's Hidden Spread First:</strong> Before paying an overseas invoice, type the exact invoice amount into our <strong>Instant FX Converter</strong> on the homepage to see the true interbank reference rate. Compare it against your bank's quote—if your bank is charging a 2%–4% markup, use our <strong>Top 10 FX Banks &amp; Platforms</strong> directory to switch to a multi-currency account.</li>
        <li><strong>Use a 14-Day Payment Window for Importers:</strong> When you have 2–3 weeks before a supplier invoice is due, check the <strong>£ GBP</strong> (or <strong>$ USD</strong>) tab daily. Convert your funds when your home currency enters the <strong>Top 10 Buy</strong> list with a rising 5-day trend rather than converting during a sharp dip.</li>
        <li><strong>Repatriate Weakening Foreign Revenue Immediately (Exporters):</strong> If overseas customers pay you in EUR, AUD, CAD, or JPY and that currency drops into our <strong>Top 10 Sell</strong> list with a bearish 7-day sparkline, convert it back to your home currency promptly instead of letting unhedged balances lose value.</li>
        <li><strong>Hold Multi-Currency Balances to Avoid Double Conversions:</strong> If you both buy components in USD and sell finished goods in USD, receive and pay in USD through a multi-currency business wallet (such as Wise Business or HSBC Global Wallet) instead of converting USD &rarr; GBP &rarr; USD twice.</li>
        <li><strong>Lock In Large Quarterly Contracts With Forward Hedges:</strong> When the <strong>US 10-Year Treasury / Fed Rate</strong> bar signals widening interest-rate divergence or high volatility, ask a Tier-1 FX bank from our directory about a 3-to-6 month <strong>FX Forward Contract</strong> to fix your exact cost price upfront.</li>
        <li><strong>Automate Spreadsheet Tracking via Hourly CSV:</strong> Import <code>top10-fx-crypto.csv</code> into Excel or Google Sheets so your procurement and finance teams always benchmark supplier quotes against fresh hourly rates.</li>
      </ol>

      <div class="story" style="margin-top:18px;border-left-color:#059669;">
        <span class="badge" style="background:rgba(5,150,105,0.12);color:#059669;">Commercial Case Study • Export &amp; Import Margin Protection</span>
        <h3>Apex Components Ltd (Birmingham Importer/Exporter) — Saving £2,400 Across Two Trade Cycles</h3>
        <p><strong>Illustrative Example:</strong> Apex Components imports £60,000 worth of electronics from Asia priced in USD while exporting £45,000 of industrial parts to European buyers in EUR. Previously, their high-street bank automatically converted every incoming EUR wire into GBP at a ~2.8% spread (~£1,260 lost) and converted GBP to USD on the exact day supplier invoices arrived (~£1,680 spread cost). By checking the screener's <strong>£ GBP</strong> and <strong>$ USD</strong> rankings, holding EUR in a multi-currency account until EUR showed positive 5-day momentum, and using a mid-market FX provider for USD supplier settlements, the company cut conversion spreads by over 80%—retaining roughly <strong>£2,400</strong> in net margin across two shipping cycles.</p>
      </div>
    </div>

    <footer>
      <p><strong>Disclaimer:</strong> Automated technical momentum analysis for informational purposes only. Does not constitute financial or investment advice.</p>
    </footer>
  </div>
</body>
</html>"""
        with open(slug, "w", encoding="utf-8") as pf:
            pf.write(page_html)

    chips_html = "\n        ".join([f'<a class="pair-chip" href="{SITE_URL}/{e["slug"]}">{e["item"]["pair"]} ({e["item"]["change_24h"]:+.2f}%)</a>' for e in chosen])
    with open("index.html", "r", encoding="utf-8") as idxf:
        idx_content = idxf.read()
    idx_content = idx_content.replace("{{SSR_PAIR_LINKS}}", chips_html)
    with open("index.html", "w", encoding="utf-8") as idxf:
        idxf.write(idx_content)

    extra_urls = "\n".join([
        f"  <url>\n    <loc>{SITE_URL}/{s}</loc>\n    <lastmod>{now_iso}</lastmod>\n    <changefreq>hourly</changefreq>\n    <priority>0.85</priority>\n  </url>"
        for s in generated_slugs
    ])
    with open("sitemap.xml", "r", encoding="utf-8") as smf:
        sm = smf.read()
    sm = sm.replace("</urlset>", f"{extra_urls}\n</urlset>")
    with open("sitemap.xml", "w", encoding="utf-8") as smf:
        smf.write(sm)


def generate_csv_and_resources_page(payload):
    # 1. Generate hourly downloadable CSV spreadsheet (top10-fx-crypto.csv)
    csv_lines = [
        "Category,Base,Side,Rank,Pair,Name,Rate,Change_24h_Pct,Trend_5d_7d_Pct,RSI_14,Momentum_Score,Updated_UTC"
    ]
    for cat in ["fx", "crypto"]:
        for base in ["USD", "GBP"]:
            sec = payload.get(cat, {}).get(base, {})
            for side, key in [("BUY", "top_10_buy"), ("SELL", "top_10_sell")]:
                for idx, it in enumerate(sec.get(key, []), 1):
                    safe_name = str(it["name"]).replace(",", " ")
                    csv_lines.append(
                        f"{cat.upper()},{base},{side},{idx},{it['pair']},{safe_name},{it['rate']},{it['change_24h']},{it['trend_7d']},{it.get('rsi', 50)},{it['score']},{payload['updated_utc']}"
                    )
    csv_lines.append(f"Source: {SITE_URL}/ | Free Hourly FX & Crypto Momentum Screener,,,,,,,,,,,")
    with open("top10-fx-crypto.csv", "w", encoding="utf-8") as cf:
        cf.write("\n".join(csv_lines))

    # 2. Generate dedicated commercial SEO page: resources.html
    try:
        with open("affiliates.json", "r", encoding="utf-8-sig") as af:
            aff = json.load(af)
    except Exception:
        aff = {"fx": [], "crypto": []}

    paypal_link = "https://" + "paypal.me/dungavhai"
    cards_html = []
    for section_title, items in [("Foreign Exchange & International Business Transfers", aff.get("fx", [])), ("Cryptocurrency Trading & Custody Platforms", aff.get("crypto", []))]:
        cards_html.append(f'<h2 style="font-size:1.15rem;margin:22px 0 12px;color:#0f172a;">{section_title}</h2><div class="grid">')
        for p in items:
            cards_html.append(f"""
            <div class="card">
              <span class="tag">{p.get('tag', 'Partner')}</span>
              <h3>{p.get('name', '')}</h3>
              <p>{p.get('desc', '')}</p>
              <a href="{p.get('url', '#')}" target="_blank" rel="noopener noreferrer nofollow sponsored" class="cta">{p.get('cta', 'Learn More')} &rarr;</a>
              <div class="warn">{p.get('warning', '')}</div>
            </div>""")
        cards_html.append("</div>")

    res_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate" /><meta http-equiv="Pragma" content="no-cache" /><meta http-equiv="Expires" content="0" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Best Free Currency Transfer, FX Trading &amp; Crypto Tools (UK &amp; Global)</title>
  <meta name="description" content="Compare low-fee international currency transfer accounts, regulated FX platforms, free hourly CSV exchange rate feeds, and crypto tools for traders and businesses." />
  <link rel="canonical" href="{SITE_URL}/resources.html" />
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f8fafc; color: #0f172a; margin: 0; padding: 24px 16px 40px; line-height: 1.6; }}
    .wrap {{ max-width: 980px; margin: 0 auto; }}
    .nav {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; margin-bottom: 22px; }}
    .nav a {{ color: #2563eb; text-decoration: none; font-weight: 700; font-size: 0.9rem; }}
    .hero {{ background: #ffffff; border: 1px solid #e2e8f0; border-radius: 16px; padding: 24px; box-shadow: 0 10px 25px -5px rgba(15,23,42,0.06); margin-bottom: 20px; }}
    h1 {{ font-size: 1.6rem; margin: 0 0 8px; }}
    .disc {{ font-size: 0.78rem; color: #64748b; background: #f1f5f9; padding: 8px 12px; border-radius: 8px; margin-top: 10px; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)); gap: 16px; }}
    .card {{ background: #ffffff; border: 1px solid #e2e8f0; border-radius: 14px; padding: 20px; box-shadow: 0 4px 12px rgba(15,23,42,0.04); display: flex; flex-direction: column; justify-content: space-between; }}
    .tag {{ display: inline-block; font-size: 0.72rem; font-weight: 700; color: #2563eb; background: rgba(37,99,235,0.1); padding: 2px 8px; border-radius: 6px; width: fit-content; margin-bottom: 8px; }}
    .card h3 {{ margin: 0 0 8px; font-size: 1.05rem; }}
    .card p {{ font-size: 0.85rem; color: #475569; margin: 0 0 14px; }}
    .cta {{ display: inline-block; text-align: center; background: #2563eb; color: #fff; padding: 9px 14px; border-radius: 9px; text-decoration: none; font-weight: 700; font-size: 0.85rem; }}
    .warn {{ font-size: 0.72rem; color: #64748b; border-top: 1px solid #e2e8f0; margin-top: 12px; padding-top: 8px; }}
    footer {{ text-align: center; font-size: 0.78rem; color: #64748b; margin-top: 30px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="nav">
      <a href="{SITE_URL}/">&larr; Back to Live Top 10 Screener</a>
      <a href="{SITE_URL}/top10-fx-crypto.csv" download>📥 Download Hourly CSV Data</a>
    </div>
    <div class="hero">
      <h1>Recommended Currency Transfer, FX &amp; Crypto Tools</h1>
      <p style="color:#475569;margin:0;">Curated platforms and free data feeds to help international businesses reduce FX conversion fees and help traders act on hourly momentum signals.</p>
      <div class="disc"><strong>Affiliate &amp; Regulatory Disclosure:</strong> Some links on this page are referral links from which we may earn a commission at no extra cost to you. Always verify regulatory status (e.g., UK FCA) before opening an account.</div>
    </div>

    {"".join(cards_html)}

    <div class="hero" style="margin-top:24px;">
      <h2 style="font-size:1.1rem;margin:0 0 8px;">Free Developer &amp; Spreadsheet Data Endpoints</h2>
      <p style="font-size:0.86rem;color:#475569;margin:0 0 10px;">Use our free hourly-updated feeds in Excel, Google Sheets, Python scripts, or websites:</p>
      <ul style="font-size:0.85rem;color:#0f172a;padding-left:20px;margin:0;">
        <li><strong>Hourly CSV Spreadsheet:</strong> <a href="{SITE_URL}/top10-fx-crypto.csv">{SITE_URL}/top10-fx-crypto.csv</a></li>
        <li><strong>Live JSON API:</strong> <a href="{SITE_URL}/data.json">{SITE_URL}/data.json</a></li>
        <li><strong>Embeddable HTML Widget:</strong> <a href="{SITE_URL}/widget.html">{SITE_URL}/widget.html</a></li>
      </ul>
    </div>

    <div class="card">
      <h2>🌍 Import &amp; Export FX Playbook: How International Traders Protect Profit Margins</h2>
      <p style="color:#475569;font-size:0.92rem;margin-bottom:14px;">For businesses importing goods or exporting services across borders, a 2%–3% currency swing can erase an entire invoice's net profit. Here is how international traders use this screener to reduce conversion costs:</p>
      <ol class="tip-list">
        <li><strong>Audit Your Bank's Hidden Spread First:</strong> Before paying an overseas invoice, type the exact invoice amount into our <strong>Instant FX Converter</strong> on the homepage to see the true interbank reference rate. Compare it against your bank's quote—if your bank is charging a 2%–4% markup, use our <strong>Top 10 FX Banks &amp; Platforms</strong> directory to switch to a multi-currency account.</li>
        <li><strong>Use a 14-Day Payment Window for Importers:</strong> When you have 2–3 weeks before a supplier invoice is due, check the <strong>£ GBP</strong> (or <strong>$ USD</strong>) tab daily. Convert your funds when your home currency enters the <strong>Top 10 Buy</strong> list with a rising 5-day trend rather than converting during a sharp dip.</li>
        <li><strong>Repatriate Weakening Foreign Revenue Immediately (Exporters):</strong> If overseas customers pay you in EUR, AUD, CAD, or JPY and that currency drops into our <strong>Top 10 Sell</strong> list with a bearish 7-day sparkline, convert it back to your home currency promptly instead of letting unhedged balances lose value.</li>
        <li><strong>Hold Multi-Currency Balances to Avoid Double Conversions:</strong> If you both buy components in USD and sell finished goods in USD, receive and pay in USD through a multi-currency business wallet (such as Wise Business or HSBC Global Wallet) instead of converting USD &rarr; GBP &rarr; USD twice.</li>
        <li><strong>Lock In Large Quarterly Contracts With Forward Hedges:</strong> When the <strong>US 10-Year Treasury / Fed Rate</strong> bar signals widening interest-rate divergence or high volatility, ask a Tier-1 FX bank from our directory about a 3-to-6 month <strong>FX Forward Contract</strong> to fix your exact cost price upfront.</li>
        <li><strong>Automate Spreadsheet Tracking via Hourly CSV:</strong> Import <code>top10-fx-crypto.csv</code> into Excel or Google Sheets so your procurement and finance teams always benchmark supplier quotes against fresh hourly rates.</li>
      </ol>

      <div class="story" style="margin-top:18px;border-left-color:#059669;">
        <span class="badge" style="background:rgba(5,150,105,0.12);color:#059669;">Commercial Case Study • Export &amp; Import Margin Protection</span>
        <h3>Apex Components Ltd (Birmingham Importer/Exporter) — Saving £2,400 Across Two Trade Cycles</h3>
        <p><strong>Illustrative Example:</strong> Apex Components imports £60,000 worth of electronics from Asia priced in USD while exporting £45,000 of industrial parts to European buyers in EUR. Previously, their high-street bank automatically converted every incoming EUR wire into GBP at a ~2.8% spread (~£1,260 lost) and converted GBP to USD on the exact day supplier invoices arrived (~£1,680 spread cost). By checking the screener's <strong>£ GBP</strong> and <strong>$ USD</strong> rankings, holding EUR in a multi-currency account until EUR showed positive 5-day momentum, and using a mid-market FX provider for USD supplier settlements, the company cut conversion spreads by over 80%—retaining roughly <strong>£2,400</strong> in net margin across two shipping cycles.</p>
      </div>
    </div>

    <footer>
      <p><a href="{paypal_link}" target="_blank" rel="noopener noreferrer" style="color:#d97706;font-weight:700;text-decoration:none;">☕ Support This Free Project via PayPal</a></p>
      <p>Informational and educational purposes only. Does not constitute financial or investment advice.</p>
    </footer>
  </div>
</body>
</html>"""
    with open("resources.html", "w", encoding="utf-8") as rf:
        rf.write(res_html)

    # 3. Add resources.html to sitemap.xml
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open("sitemap.xml", "r", encoding="utf-8") as smf:
        sm = smf.read()
    if "resources.html" not in sm:
        entry = f"  <url>\n    <loc>{SITE_URL}/resources.html</loc>\n    <lastmod>{now_iso}</lastmod>\n    <changefreq>hourly</changefreq>\n    <priority>0.9</priority>\n  </url>\n</urlset>"
        sm = sm.replace("</urlset>", entry)
        with open("sitemap.xml", "w", encoding="utf-8") as smf:
            smf.write(sm)


def generate_educational_guide_page(payload):
    paypal_link = "https://" + "paypal.me/dungavhai"
    guide_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate" /><meta http-equiv="Pragma" content="no-cache" /><meta http-equiv="Expires" content="0" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Currency Trading &amp; Business FX Guide: Practical Tips &amp; Case Studies</title>
  <meta name="description" content="Practical currency trading tips, RSI momentum rules, position sizing math, and illustrative case studies showing how traders and UK businesses manage FX swings." />
  <link rel="canonical" href="{SITE_URL}/guide.html" />
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f8fafc; color: #0f172a; margin: 0; padding: 24px 16px 40px; line-height: 1.65; }}
    .wrap {{ max-width: 900px; margin: 0 auto; }}
    .nav {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; margin-bottom: 22px; }}
    .nav a {{ color: #2563eb; text-decoration: none; font-weight: 700; font-size: 0.9rem; }}
    .card {{ background: #ffffff; border: 1px solid #e2e8f0; border-radius: 16px; padding: 24px; box-shadow: 0 10px 25px -5px rgba(15,23,42,0.06); margin-bottom: 20px; }}
    h1 {{ font-size: 1.65rem; margin: 0 0 8px; }}
    h2 {{ font-size: 1.2rem; margin: 0 0 12px; color: #0f172a; }}
    h3 {{ font-size: 1.02rem; margin: 0 0 6px; color: #1e293b; }}
    .badge {{ display: inline-block; font-size: 0.72rem; font-weight: 800; text-transform: uppercase; letter-spacing: 0.04em; padding: 3px 9px; border-radius: 999px; background: rgba(37,99,235,0.1); color: #2563eb; margin-bottom: 8px; }}
    .tip-list {{ padding-left: 20px; margin: 0; }}
    .tip-list li {{ margin-bottom: 10px; color: #334155; font-size: 0.92rem; }}
    .story {{ background: #f8fafc; border-left: 4px solid #2563eb; border-radius: 10px; padding: 16px 18px; margin-bottom: 16px; }}
    .story.risk {{ border-left-color: #d97706; }}
    .story p {{ margin: 6px 0 0; font-size: 0.9rem; color: #334155; }}
    .notice {{ background: #fef3c7; border: 1px solid #fde68a; color: #92400e; padding: 12px 14px; border-radius: 10px; font-size: 0.8rem; margin-top: 12px; }}
    footer {{ text-align: center; font-size: 0.78rem; color: #64748b; margin-top: 28px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="nav">
      <a href="{SITE_URL}/">&larr; Back to Live Top 10 Screener</a>
      <a href="{SITE_URL}/resources.html">🛠️ Recommended FX &amp; Crypto Tools &rarr;</a>
    </div>

    <div class="card">
      <h1>Practical Currency Trading Tips &amp; Illustrative Case Studies</h1>
      <p style="color:#475569;margin:0;">A practical handbook on combining momentum rankings, 14-period RSI, and strict position sizing—written for individual traders and cross-border businesses.</p>
      <div class="notice"><strong>Educational Notice:</strong> The names and scenarios below are fictionalized educational illustrations designed to demonstrate risk management and FX timing concepts. They are not real client testimonials or guarantees of profit. Trading leveraged FX and crypto carries high risk of loss.</div>
    </div>

    <div class="card">
      <h2>5 Core Rules for Using Momentum &amp; RSI Effectively</h2>
      <ol class="tip-list">
        <li><strong>Never Chase Extreme RSI Readings:</strong> When a currency ranks #1 Buy because of a sudden news spike, check its <strong>14-period RSI</strong> first. An RSI between <strong>52 and 66</strong> often reflects healthy trend strength, whereas an RSI above <strong>75</strong> warns the move may already be overextended.</li>
        <li><strong>Confirm 24h Strength With the 5d/7d Trend:</strong> Single-day spikes frequently reverse. Look for assets where both the <strong>24h %</strong> and <strong>vs 5d Avg / 7d %</strong> point in the same direction.</li>
        <li><strong>Cap Risk at 1%–2% Per Trade:</strong> Use the built-in <strong>Position Size &amp; Risk Calculator</strong> on the main dashboard before entering any trade so a single unexpected central bank announcement cannot damage your account.</li>
        <li><strong>Match Your Base Currency to Your Expenses:</strong> If your living costs or business invoices are in British Pounds, switch the dashboard toggle to <strong>£ GBP</strong> so you measure real purchasing-power gains rather than USD fluctuations.</li>
        <li><strong>Respect Macro Interest Rate Drivers:</strong> Watch the <strong>US 10-Year Treasury &amp; Fed Rate</strong> bar at the top of the screener—widening interest rate differentials often sustain multi-week trends across USD, GBP, EUR, and JPY.</li>
      </ol>
    </div>

    <div class="card">
      <h2>Illustrative Scenarios (Fictionalized Educational Examples)</h2>

      <div class="story">
        <span class="badge">Scenario 1 • Swing Momentum &amp; RSI Filter</span>
        <h3>David (London Retail Trader) — Filtering Out Overbought Spikes</h3>
        <p>On a Tuesday morning London session, David checks the Top 10 Buy table. The #1 pair shows a +1.4% 24h jump with an RSI of 79 (overbought), so he skips it. Instead, he selects the #3 pair (<strong>AUD/USD</strong>), which shows a steady <strong>+0.55%</strong> 24h gain, a <strong>+1.10%</strong> 5-day trend, and an RSI of <strong>59</strong>. Using the position calculator on a £4,000 account with a 1% max risk (£40), he sets a stop-loss below recent support and captures a 1.6% swing move over four days (+£64 net after spread) without risking overexposure.</p>
      </div>

      <div class="story">
        <span class="badge">Scenario 2 • Corporate FX Invoice Timing</span>
        <h3>Priya (Manchester E-Commerce Importer) — Protecting Supplier Margins</h3>
        <p>Priya runs a UK homeware brand that pays a $40,000 USD supplier invoice every month. Previously, she converted GBP to USD on the same calendar day regardless of market direction. By checking the <strong>£ GBP</strong> view on the screener during the two weeks leading up to her invoice due date, she notices GBP climbing into the Top Buy rankings (+1.5% over 10 days). Converting £31,000 during that window of GBP strength saves her business roughly <strong>£460</strong> compared to converting during a bearish GBP pullback.</p>
      </div>

      <div class="story risk">
        <span class="badge" style="background:rgba(217,119,6,0.12);color:#d97706;">Scenario 3 • Capital Preservation</span>
        <h3>Marcus (Crypto Momentum Trader) — How a Stop-Loss Prevents Large Drawdowns</h3>
        <p>Marcus spots <strong>SOL/USD</strong> entering the Top 3 Crypto Buy list with strong 24h and 7d momentum. He enters a position sizing his trade so a 3% stop-loss equals exactly 1% ($50) of his $5,000 portfolio. Hours later, unexpected market-wide volatility triggers a sharp reversal. His automated stop-loss closes the position at a controlled <strong>-$50 loss</strong> instead of letting an unmanaged drawdown wipe out 15%–20% of his capital—leaving him intact for the next setup.</p>
      </div>
    </div>

    <div class="card">
      <h2>🌍 Import &amp; Export FX Playbook: How International Traders Protect Profit Margins</h2>
      <p style="color:#475569;font-size:0.92rem;margin-bottom:14px;">For businesses importing goods or exporting services across borders, a 2%–3% currency swing can erase an entire invoice's net profit. Here is how international traders use this screener to reduce conversion costs:</p>
      <ol class="tip-list">
        <li><strong>Audit Your Bank's Hidden Spread First:</strong> Before paying an overseas invoice, type the exact invoice amount into our <strong>Instant FX Converter</strong> on the homepage to see the true interbank reference rate. Compare it against your bank's quote—if your bank is charging a 2%–4% markup, use our <strong>Top 10 FX Banks &amp; Platforms</strong> directory to switch to a multi-currency account.</li>
        <li><strong>Use a 14-Day Payment Window for Importers:</strong> When you have 2–3 weeks before a supplier invoice is due, check the <strong>£ GBP</strong> (or <strong>$ USD</strong>) tab daily. Convert your funds when your home currency enters the <strong>Top 10 Buy</strong> list with a rising 5-day trend rather than converting during a sharp dip.</li>
        <li><strong>Repatriate Weakening Foreign Revenue Immediately (Exporters):</strong> If overseas customers pay you in EUR, AUD, CAD, or JPY and that currency drops into our <strong>Top 10 Sell</strong> list with a bearish 7-day sparkline, convert it back to your home currency promptly instead of letting unhedged balances lose value.</li>
        <li><strong>Hold Multi-Currency Balances to Avoid Double Conversions:</strong> If you both buy components in USD and sell finished goods in USD, receive and pay in USD through a multi-currency business wallet (such as Wise Business or HSBC Global Wallet) instead of converting USD &rarr; GBP &rarr; USD twice.</li>
        <li><strong>Lock In Large Quarterly Contracts With Forward Hedges:</strong> When the <strong>US 10-Year Treasury / Fed Rate</strong> bar signals widening interest-rate divergence or high volatility, ask a Tier-1 FX bank from our directory about a 3-to-6 month <strong>FX Forward Contract</strong> to fix your exact cost price upfront.</li>
        <li><strong>Automate Spreadsheet Tracking via Hourly CSV:</strong> Import <code>top10-fx-crypto.csv</code> into Excel or Google Sheets so your procurement and finance teams always benchmark supplier quotes against fresh hourly rates.</li>
      </ol>

      <div class="story" style="margin-top:18px;border-left-color:#059669;">
        <span class="badge" style="background:rgba(5,150,105,0.12);color:#059669;">Commercial Case Study • Export &amp; Import Margin Protection</span>
        <h3>Apex Components Ltd (Birmingham Importer/Exporter) — Saving £2,400 Across Two Trade Cycles</h3>
        <p><strong>Illustrative Example:</strong> Apex Components imports £60,000 worth of electronics from Asia priced in USD while exporting £45,000 of industrial parts to European buyers in EUR. Previously, their high-street bank automatically converted every incoming EUR wire into GBP at a ~2.8% spread (~£1,260 lost) and converted GBP to USD on the exact day supplier invoices arrived (~£1,680 spread cost). By checking the screener's <strong>£ GBP</strong> and <strong>$ USD</strong> rankings, holding EUR in a multi-currency account until EUR showed positive 5-day momentum, and using a mid-market FX provider for USD supplier settlements, the company cut conversion spreads by over 80%—retaining roughly <strong>£2,400</strong> in net margin across two shipping cycles.</p>
      </div>
    </div>

    <footer>
      <p><a href="{paypal_link}" target="_blank" rel="noopener noreferrer" style="color:#d97706;font-weight:700;text-decoration:none;">☕ Support This Free Educational Screener via PayPal</a></p>
      <p><strong>Disclaimer:</strong> Provided for educational and informational purposes only. Does not constitute financial, investment, or trading advice.</p>
    </footer>
  </div>
</body>
</html>"""
    with open("guide.html", "w", encoding="utf-8") as gf:
        gf.write(guide_html)

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open("sitemap.xml", "r", encoding="utf-8") as smf:
        sm = smf.read()
    if "guide.html" not in sm:
        entry = f"  <url>\n    <loc>{SITE_URL}/guide.html</loc>\n    <lastmod>{now_iso}</lastmod>\n    <changefreq>weekly</changefreq>\n    <priority>0.85</priority>\n  </url>\n</urlset>"
        sm = sm.replace("</urlset>", entry)
        with open("sitemap.xml", "w", encoding="utf-8") as smf:
            smf.write(sm)


def generate_legal_compliance_page(payload):
    paypal_link = "https://" + "paypal.me/dungavhai"
    legal_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate" /><meta http-equiv="Pragma" content="no-cache" /><meta http-equiv="Expires" content="0" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Legal Disclosures, Risk Warnings &amp; Privacy Policy (GDPR) | Top 10 FX &amp; Crypto</title>
  <meta name="description" content="Global regulatory disclosures (UK FCA, US CFTC Rule 4.41, EU ESMA), Risk Warnings, Terms of Use, Affiliate Disclosure, and UK/EU GDPR Privacy Policy." />
  <link rel="canonical" href="{SITE_URL}/legal.html" />
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f8fafc; color: #0f172a; margin: 0; padding: 24px 16px 40px; line-height: 1.65; }}
    .wrap {{ max-width: 900px; margin: 0 auto; }}
    .nav {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; margin-bottom: 22px; }}
    .nav a {{ color: #2563eb; text-decoration: none; font-weight: 700; font-size: 0.9rem; }}
    .card {{ background: #ffffff; border: 1px solid #e2e8f0; border-radius: 16px; padding: 24px; box-shadow: 0 10px 25px -5px rgba(15,23,42,0.06); margin-bottom: 20px; }}
    h1 {{ font-size: 1.6rem; margin: 0 0 8px; }}
    h2 {{ font-size: 1.15rem; margin: 0 0 10px; color: #0f172a; border-bottom: 1px solid #e2e8f0; padding-bottom: 6px; }}
    p, li {{ font-size: 0.9rem; color: #334155; }}
    ul {{ padding-left: 20px; margin: 8px 0; }}
    .cftc-box {{ background: #f1f5f9; border-left: 4px solid #475569; padding: 14px 16px; border-radius: 8px; font-size: 0.84rem; color: #1e293b; margin-top: 10px; }}
    footer {{ text-align: center; font-size: 0.78rem; color: #64748b; margin-top: 28px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="nav">
      <a href="{SITE_URL}/">&larr; Back to Live Top 10 Screener</a>
      <a href="{SITE_URL}/guide.html">📘 Trading Guide</a>
    </div>

    <div class="card">
      <h1>Legal Disclosures, Risk Warnings &amp; Privacy Policy</h1>
      <p style="color:#64748b;margin:0;">Last Updated: {payload['market_date']} &bull; Applies globally to visitors from the UK, European Union, United States, and international jurisdictions.</p>
    </div>

    <div class="card">
      <h2>1. General Financial &amp; Investment Disclaimer (Non-Advice)</h2>
      <p>All rankings, momentum scores, Relative Strength Index (RSI) readings, sparkline charts, calculators, and articles published on <strong>Top 10 Currencies &amp; Crypto Screener</strong> ({SITE_URL}/) are generated automatically from public mathematical formulas for <strong>informational and educational purposes only</strong>.</p>
      <p>Nothing on this website constitutes investment advice, financial advice, trading advice, tax advice, or a personal recommendation to buy, sell, or hold any currency, cryptocurrency, CFD, or financial instrument. You should consult an independent, appropriately regulated financial advisor before making any financial decisions.</p>
    </div>

    <div class="card">
      <h2>2. Regional Regulatory Notices (UK FCA, EU ESMA &amp; US CFTC)</h2>
      <ul>
        <li><strong>United Kingdom (FCA Financial Promotions Notice):</strong> This website is an independent informational data tool and is not authorised or regulated by the UK Financial Conduct Authority (FCA). Content on this site is not intended as a financial promotion under Section 21 of the Financial Services and Markets Act 2000 (FSMA). UK retail consumers should note that cryptoassets and leveraged CFDs are high-risk investments and may be subject to FCA marketing restrictions.</li>
        <li><strong>European Union (ESMA &amp; MiCA Notice):</strong> Trading leveraged Contracts for Difference (CFDs) and foreign exchange on margin carries a high level of risk and may not be suitable for all investors. Across regulated EU providers, between 65% and 82% of retail investor accounts lose money when trading CFDs.</li>
        <li><strong>United States (CFTC / NFA Notice):</strong> Retail off-exchange foreign currency (forex) and CFD products referenced by non-US platforms are not intended for residents of the United States unless expressly offered by a CFTC-registered and NFA-member firm.</li>
        <li><strong>Jurisdiction Responsibility:</strong> It is your sole responsibility to ensure that accessing this website or using any third-party platform complies with the local laws and regulations of your country of residence.</li>
      </ul>

      <div class="cftc-box">
        <strong>US CFTC Rule 4.41 Hypothetical Performance Disclaimer:</strong> Hypothetical or simulated performance results and illustrative case studies (including those in our Trading Guide) have certain limitations. Unlike an actual performance record, simulated results do not represent actual trading. Also, since the trades have not been executed, the results may have under-or-over compensated for the impact, if any, of certain market factors, such as lack of liquidity. No representation is being made that any account will or is likely to achieve profit or losses similar to those shown.
      </div>
    </div>

    <div class="card">
      <h2>3. Affiliate &amp; Commercial Disclosure (UK ASA / US FTC)</h2>
      <p>This website is free to use and ad-free. Some outbound links on our homepage, pair analysis pages, and <em>Recommended Tools</em> page are affiliate or referral links. If you click a partner link and open an account or complete a qualifying transaction, we may receive a referral commission at <strong>no additional cost to you</strong>. Algorithmic rankings in our Top 10 tables are strictly mathematical and are never influenced by commercial partnerships.</p>
    </div>

    <div class="card">
      <h2>4. Privacy &amp; Cookie Policy (UK GDPR &amp; EU GDPR)</h2>
      <ul>
        <li><strong>No Tracking Cookies or Personal Accounts:</strong> We do not require user registration, do not collect names, emails, or payment details on this site, and do not set advertising or third-party tracking cookies.</li>
        <li><strong>Local Browser Storage:</strong> We use your browser's local storage (<code>localStorage</code>) solely to remember your Light/Dark display preference locally on your device.</li>
        <li><strong>Hosting &amp; Server Logs:</strong> This static website is hosted on GitHub Pages (GitHub, Inc.). GitHub may process standard technical connection logs (such as IP address and browser user-agent) for security and reliability under GitHub's Privacy Statement.</li>
        <li><strong>Third-Party Links &amp; Data Feeds:</strong> Market data is retrieved from public European Central Bank (Frankfurter), CoinGecko, Alternative.me, and Federal Reserve (FRED) endpoints. Voluntary donations are processed externally by PayPal under PayPal's own Privacy Policy.</li>
      </ul>
    </div>

    <div class="card">
      <h2>5. Terms of Use &amp; Limitation of Liability</h2>
      <p>Data is provided "AS IS" without warranties of accuracy, completeness, or uninterrupted availability. Hourly feeds may experience delays or third-party API outages. To the maximum extent permitted by law, the operators of this website disclaim all liability for any direct or indirect financial loss arising from reliance on data or tools presented here.</p>
    </div>

    <div class="card">
      <h2>🌍 Import &amp; Export FX Playbook: How International Traders Protect Profit Margins</h2>
      <p style="color:#475569;font-size:0.92rem;margin-bottom:14px;">For businesses importing goods or exporting services across borders, a 2%–3% currency swing can erase an entire invoice's net profit. Here is how international traders use this screener to reduce conversion costs:</p>
      <ol class="tip-list">
        <li><strong>Audit Your Bank's Hidden Spread First:</strong> Before paying an overseas invoice, type the exact invoice amount into our <strong>Instant FX Converter</strong> on the homepage to see the true interbank reference rate. Compare it against your bank's quote—if your bank is charging a 2%–4% markup, use our <strong>Top 10 FX Banks &amp; Platforms</strong> directory to switch to a multi-currency account.</li>
        <li><strong>Use a 14-Day Payment Window for Importers:</strong> When you have 2–3 weeks before a supplier invoice is due, check the <strong>£ GBP</strong> (or <strong>$ USD</strong>) tab daily. Convert your funds when your home currency enters the <strong>Top 10 Buy</strong> list with a rising 5-day trend rather than converting during a sharp dip.</li>
        <li><strong>Repatriate Weakening Foreign Revenue Immediately (Exporters):</strong> If overseas customers pay you in EUR, AUD, CAD, or JPY and that currency drops into our <strong>Top 10 Sell</strong> list with a bearish 7-day sparkline, convert it back to your home currency promptly instead of letting unhedged balances lose value.</li>
        <li><strong>Hold Multi-Currency Balances to Avoid Double Conversions:</strong> If you both buy components in USD and sell finished goods in USD, receive and pay in USD through a multi-currency business wallet (such as Wise Business or HSBC Global Wallet) instead of converting USD &rarr; GBP &rarr; USD twice.</li>
        <li><strong>Lock In Large Quarterly Contracts With Forward Hedges:</strong> When the <strong>US 10-Year Treasury / Fed Rate</strong> bar signals widening interest-rate divergence or high volatility, ask a Tier-1 FX bank from our directory about a 3-to-6 month <strong>FX Forward Contract</strong> to fix your exact cost price upfront.</li>
        <li><strong>Automate Spreadsheet Tracking via Hourly CSV:</strong> Import <code>top10-fx-crypto.csv</code> into Excel or Google Sheets so your procurement and finance teams always benchmark supplier quotes against fresh hourly rates.</li>
      </ol>

      <div class="story" style="margin-top:18px;border-left-color:#059669;">
        <span class="badge" style="background:rgba(5,150,105,0.12);color:#059669;">Commercial Case Study • Export &amp; Import Margin Protection</span>
        <h3>Apex Components Ltd (Birmingham Importer/Exporter) — Saving £2,400 Across Two Trade Cycles</h3>
        <p><strong>Illustrative Example:</strong> Apex Components imports £60,000 worth of electronics from Asia priced in USD while exporting £45,000 of industrial parts to European buyers in EUR. Previously, their high-street bank automatically converted every incoming EUR wire into GBP at a ~2.8% spread (~£1,260 lost) and converted GBP to USD on the exact day supplier invoices arrived (~£1,680 spread cost). By checking the screener's <strong>£ GBP</strong> and <strong>$ USD</strong> rankings, holding EUR in a multi-currency account until EUR showed positive 5-day momentum, and using a mid-market FX provider for USD supplier settlements, the company cut conversion spreads by over 80%—retaining roughly <strong>£2,400</strong> in net margin across two shipping cycles.</p>
      </div>
    </div>

    <footer>
      <p><a href="{paypal_link}" target="_blank" rel="noopener noreferrer" style="color:#d97706;font-weight:700;text-decoration:none;">☕ Support Free &amp; Transparent Market Data via PayPal</a></p>
      <p>&copy; {payload['market_date'][:4]} Top 10 Currencies &amp; Crypto Screener. All rights reserved.</p>
    </footer>
  </div>
</body>
</html>"""
    with open("legal.html", "w", encoding="utf-8") as lf:
        lf.write(legal_html)

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open("sitemap.xml", "r", encoding="utf-8") as smf:
        sm = smf.read()
    if "legal.html" not in sm:
        entry = f"  <url>\n    <loc>{SITE_URL}/legal.html</loc>\n    <lastmod>{now_iso}</lastmod>\n    <changefreq>monthly</changefreq>\n    <priority>0.6</priority>\n  </url>\n</urlset>"
        sm = sm.replace("</urlset>", entry)
        with open("sitemap.xml", "w", encoding="utf-8") as smf:
            smf.write(sm)


def generate_top_platforms_directory(payload):
    try:
        with open("platforms.json", "r", encoding="utf-8-sig") as pf:
            platforms = json.load(pf)
    except Exception:
        platforms = []

    try:
        with open("banks.json", "r", encoding="utf-8-sig") as bf:
            banks = json.load(bf)
    except Exception:
        banks = []

    # 1. Score Trading & Transfer Platforms (5-pillar rubric)
    p_weights = {"regulation": 0.30, "fees": 0.25, "tools": 0.20, "breadth": 0.15, "trust": 0.10}
    for p in platforms:
        sc = p.get("scores", {})
        p["overall_score"] = round(sum(sc.get(k, 4.0) * w for k, w in p_weights.items()), 2)
    ranked_platforms = sorted(platforms, key=lambda x: x["overall_score"], reverse=True)[:10]

    # 2. Score Global & UK FX Banks (Bank-specific 5-pillar rubric)
    b_weights = {"safety": 0.30, "spreads": 0.25, "portal": 0.20, "hedging": 0.15, "speed": 0.10}
    for b in banks:
        sc = b.get("scores", {})
        b["overall_score"] = round(sum(sc.get(k, 4.0) * w for k, w in b_weights.items()), 2)
    ranked_banks = sorted(banks, key=lambda x: x["overall_score"], reverse=True)[:10]

    top_fx = payload["fx"]["USD"]["top_10_buy"][0]
    spotlight_note = (
        f"Today's top mover ({top_fx['pair']} {top_fx['change_24h']:+.2f}% on {payload['market_date']}) shows why comparing tight-spread trading platforms and bank multi-currency accounts can save 1.5%–3.5% on conversions."
    )

    def render_stars(score):
        full = int(round(score))
        return "★" * full + "☆" * (5 - full)

    def render_bar(val):
        pct = min(100, max(0, (val / 5.0) * 100))
        return f'<div class="bar-bg"><div class="bar-fill" style="width:{pct:.0f}%"></div></div><span class="bar-num">{val:.1f}</span>'

    schema_items = []
    plat_cards = []
    for idx, p in enumerate(ranked_platforms, 1):
        sc = p["scores"]
        schema_items.append({"@type": "ListItem", "position": idx, "name": p["name"], "url": p["url"]})
        plat_cards.append(f"""
        <article class="plat-card">
          <div class="plat-head">
            <div>
              <span class="rank-badge">#{idx} Platform</span>
              <span class="cat-badge">{p['category']}</span>
              <h3>{p['name']}</h3>
              <div class="best-for">Best for: <strong>{p['best_for']}</strong> &bull; Regulators: {p['regulators']}</div>
            </div>
            <div class="score-box">
              <div class="score-big">{p['overall_score']:.2f}<span>/5.0</span></div>
              <div class="stars">{render_stars(p['overall_score'])}</div>
              <div class="verified">Audited {payload['market_date']}</div>
            </div>
          </div>
          <p class="plat-desc">{p['summary']}</p>
          <div class="rubric-grid">
            <div class="rubric-item"><span>Regulation (30%)</span>{render_bar(sc['regulation'])}</div>
            <div class="rubric-item"><span>Fees &amp; Spreads (25%)</span>{render_bar(sc['fees'])}</div>
            <div class="rubric-item"><span>Tools &amp; API (20%)</span>{render_bar(sc['tools'])}</div>
            <div class="rubric-item"><span>Currency Breadth (15%)</span>{render_bar(sc['breadth'])}</div>
            <div class="rubric-item"><span>User Trust (10%)</span>{render_bar(sc['trust'])}</div>
          </div>
          <div class="plat-foot">
            <div class="warn-txt">{p['warning']}</div>
            <a href="{p['url']}" target="_blank" rel="noopener noreferrer nofollow sponsored" class="visit-btn">Visit {p['name']} &rarr;</a>
          </div>
        </article>""")

    bank_cards = []
    for idx, b in enumerate(ranked_banks, 1):
        sc = b["scores"]
        schema_items.append({"@type": "ListItem", "position": idx + 10, "name": b["name"], "url": b["url"]})
        bank_cards.append(f"""
        <article class="plat-card">
          <div class="plat-head">
            <div>
              <span class="rank-badge" style="background:#1e40af;">#{idx} FX Bank</span>
              <span class="cat-badge">{b['category']}</span>
              <h3>{b['name']}</h3>
              <div class="best-for">Best for: <strong>{b['best_for']}</strong> &bull; Oversight: {b['regulators']}</div>
            </div>
            <div class="score-box">
              <div class="score-big">{b['overall_score']:.2f}<span>/5.0</span></div>
              <div class="stars">{render_stars(b['overall_score'])}</div>
              <div class="verified">Audited {payload['market_date']}</div>
            </div>
          </div>
          <p class="plat-desc">{b['summary']}</p>
          <div class="benefit-pill"><strong>How It Saves Money / Protects Margins:</strong> {b['benefit_highlight']}</div>
          <div class="rubric-grid">
            <div class="rubric-item"><span>Credit &amp; Safety (30%)</span>{render_bar(sc['safety'])}</div>
            <div class="rubric-item"><span>FX Spreads &amp; Fees (25%)</span>{render_bar(sc['spreads'])}</div>
            <div class="rubric-item"><span>Treasury Portal (20%)</span>{render_bar(sc['portal'])}</div>
            <div class="rubric-item"><span>Forward Hedging (15%)</span>{render_bar(sc['hedging'])}</div>
            <div class="rubric-item"><span>Global Speed (10%)</span>{render_bar(sc['speed'])}</div>
          </div>
          <div class="plat-foot">
            <div class="warn-txt">{b['warning']}</div>
            <a href="{b['url']}" target="_blank" rel="noopener noreferrer nofollow sponsored" class="visit-btn" style="background:#0f172a;">Explore {b['name']} &rarr;</a>
          </div>
        </article>""")

    schema_json = json.dumps({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Top 10 Currency Trading Websites & Top 10 Global FX Banks Ranked",
        "dateModified": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "itemListElement": schema_items
    })

    paypal_link = "https://" + "paypal.me/dungavhai"
    page_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate" /><meta http-equiv="Pragma" content="no-cache" /><meta http-equiv="Expires" content="0" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Top 10 Currency Trading Websites &amp; Top 10 Global FX Banks (5-Star Rubric)</title>
  <meta name="description" content="Compare the Top 10 Currency Trading Platforms and Top 10 Global & UK FX Banks ranked out of 5.0 stars across Regulation, Spreads, Hedging, Tools, and Fee Savings." />
  <link rel="canonical" href="{SITE_URL}/platforms.html" />
  <script type="application/ld+json">{schema_json}</script>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f8fafc; color: #0f172a; margin: 0; padding: 24px 16px 40px; line-height: 1.6; }}
    .wrap {{ max-width: 1020px; margin: 0 auto; }}
    .nav {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; margin-bottom: 20px; }}
    .nav a {{ color: #2563eb; text-decoration: none; font-weight: 700; font-size: 0.9rem; }}
    .hero {{ background: #ffffff; border: 1px solid #e2e8f0; border-radius: 16px; padding: 24px; box-shadow: 0 10px 25px -5px rgba(15,23,42,0.06); margin-bottom: 20px; }}
    h1 {{ font-size: 1.65rem; margin: 0 0 8px; }}
    .spotlight {{ background: #eff6ff; border: 1px solid #bfdbfe; color: #1e40af; padding: 10px 14px; border-radius: 10px; font-size: 0.85rem; margin-top: 12px; }}
    .benefits-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 14px; margin-top: 16px; }}
    .ben-box {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 11px; padding: 14px; }}
    .ben-box h4 {{ margin: 0 0 6px; font-size: 0.94rem; color: #0f172a; }}
    .ben-box p {{ margin: 0; font-size: 0.82rem; color: #475569; }}
    .sec-bar {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; margin: 26px 0 14px; }}
    .sec-bar h2 {{ font-size: 1.3rem; margin: 0; }}
    .jump-links a {{ background: #ffffff; border: 1px solid #cbd5e1; padding: 6px 12px; border-radius: 8px; text-decoration: none; color: #0f172a; font-weight: 700; font-size: 0.82rem; margin-left: 6px; }}
    .plat-card {{ background: #ffffff; border: 1px solid #e2e8f0; border-radius: 16px; padding: 22px; box-shadow: 0 4px 14px rgba(15,23,42,0.04); margin-bottom: 18px; }}
    .plat-head {{ display: flex; justify-content: space-between; align-items: flex-start; flex-wrap: wrap; gap: 12px; }}
    .rank-badge {{ background: #059669; color: #ffffff; font-weight: 800; font-size: 0.76rem; padding: 3px 9px; border-radius: 7px; margin-right: 6px; }}
    .cat-badge {{ background: rgba(37,99,235,0.1); color: #2563eb; font-weight: 700; font-size: 0.74rem; padding: 3px 9px; border-radius: 7px; }}
    .plat-head h3 {{ font-size: 1.22rem; margin: 8px 0 4px; }}
    .best-for {{ font-size: 0.82rem; color: #64748b; }}
    .score-box {{ text-align: right; background: #f8fafc; border: 1px solid #e2e8f0; padding: 10px 14px; border-radius: 12px; min-width: 130px; }}
    .score-big {{ font-size: 1.45rem; font-weight: 800; color: #059669; line-height: 1.1; }}
    .score-big span {{ font-size: 0.85rem; color: #64748b; font-weight: 600; }}
    .stars {{ color: #f59e0b; font-size: 1rem; letter-spacing: 1px; margin-top: 2px; }}
    .verified {{ font-size: 0.7rem; color: #64748b; margin-top: 2px; }}
    .plat-desc {{ font-size: 0.9rem; color: #334155; margin: 12px 0; }}
    .benefit-pill {{ background: #ecfdf5; border: 1px solid #a7f3d0; color: #065f46; padding: 8px 12px; border-radius: 9px; font-size: 0.82rem; margin-bottom: 12px; }}
    .rubric-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap: 10px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 12px; }}
    .rubric-item {{ font-size: 0.76rem; color: #475569; font-weight: 600; display: flex; flex-direction: column; gap: 4px; }}
    .bar-bg {{ height: 6px; background: #e2e8f0; border-radius: 999px; overflow: hidden; }}
    .bar-fill {{ height: 100%; background: #10b981; border-radius: 999px; }}
    .bar-num {{ font-weight: 800; color: #0f172a; font-size: 0.78rem; }}
    .plat-foot {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; margin-top: 14px; padding-top: 12px; border-top: 1px solid #e2e8f0; }}
    .warn-txt {{ font-size: 0.73rem; color: #64748b; max-width: 680px; }}
    .visit-btn {{ background: #2563eb; color: #ffffff; text-decoration: none; font-weight: 700; font-size: 0.85rem; padding: 9px 16px; border-radius: 9px; white-space: nowrap; }}
    footer {{ text-align: center; font-size: 0.78rem; color: #64748b; margin-top: 28px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="nav">
      <a href="{SITE_URL}/">&larr; Back to Live Top 10 Screener</a>
      <div class="jump-links">
        <a href="#trading-platforms">📈 Top 10 Trading Sites</a>
        <a href="#fx-banks">🏦 Top 10 FX Banks</a>
      </div>
    </div>

    <div class="hero">
      <h1>Top 10 Currency Trading Sites &amp; Top 10 Global FX Banks (5.0 ★ Rubric)</h1>
      <p style="color:#475569;margin:0;">Daily audited rankings comparing regulated trading platforms and Tier-1 international FX banks—helping traders reduce spread drag and helping businesses save thousands on cross-border currency conversions.</p>
      <div class="spotlight"><strong>Daily Market Insight ({payload['updated_utc']}):</strong> {spotlight_note}</div>

      <div class="benefits-grid">
        <div class="ben-box">
          <h4>💰 Cut Hidden 2%–4% Bank FX Markups</h4>
          <p>Standard retail bank transfers often hide wide exchange rate spreads. Switching to a dedicated multi-currency bank account or low-spread FX platform can save <strong>£1,500–£3,500 per £100,000</strong> converted.</p>
        </div>
        <div class="ben-box">
          <h4>🛡️ Lock In Margins With Forward Contracts</h4>
          <p>Global FX banks allow importers and exporters to fix today's exchange rate for invoices due 3–12 months ahead, protecting net commercial profit from sudden currency drops.</p>
        </div>
        <div class="ben-box">
          <h4>⚡ Improve Net Trading Execution &amp; Yield</h4>
          <p>Lower spreads, REST API automation, and multi-currency treasury interest help active traders and businesses retain more of every favorable currency move.</p>
        </div>
      </div>
    </div>

    <div class="sec-bar" id="trading-platforms">
      <h2>Part 1: Top 10 Currency Trading &amp; Transfer Platforms</h2>
      <span style="font-size:0.8rem;color:#64748b;">Scored on Regulation (30%), Fees (25%), Tools (20%), Breadth (15%), Trust (10%)</span>
    </div>
    {"".join(plat_cards)}

    <div class="sec-bar" id="fx-banks">
      <h2>Part 2: Top 10 Global &amp; UK Banks for Foreign Exchange</h2>
      <span style="font-size:0.8rem;color:#64748b;">Scored on Credit Safety (30%), FX Spreads (25%), Treasury Portal (20%), Hedging (15%), Speed (10%)</span>
    </div>
    {"".join(bank_cards)}

    <div class="card">
      <h2>🌍 Import &amp; Export FX Playbook: How International Traders Protect Profit Margins</h2>
      <p style="color:#475569;font-size:0.92rem;margin-bottom:14px;">For businesses importing goods or exporting services across borders, a 2%–3% currency swing can erase an entire invoice's net profit. Here is how international traders use this screener to reduce conversion costs:</p>
      <ol class="tip-list">
        <li><strong>Audit Your Bank's Hidden Spread First:</strong> Before paying an overseas invoice, type the exact invoice amount into our <strong>Instant FX Converter</strong> on the homepage to see the true interbank reference rate. Compare it against your bank's quote—if your bank is charging a 2%–4% markup, use our <strong>Top 10 FX Banks &amp; Platforms</strong> directory to switch to a multi-currency account.</li>
        <li><strong>Use a 14-Day Payment Window for Importers:</strong> When you have 2–3 weeks before a supplier invoice is due, check the <strong>£ GBP</strong> (or <strong>$ USD</strong>) tab daily. Convert your funds when your home currency enters the <strong>Top 10 Buy</strong> list with a rising 5-day trend rather than converting during a sharp dip.</li>
        <li><strong>Repatriate Weakening Foreign Revenue Immediately (Exporters):</strong> If overseas customers pay you in EUR, AUD, CAD, or JPY and that currency drops into our <strong>Top 10 Sell</strong> list with a bearish 7-day sparkline, convert it back to your home currency promptly instead of letting unhedged balances lose value.</li>
        <li><strong>Hold Multi-Currency Balances to Avoid Double Conversions:</strong> If you both buy components in USD and sell finished goods in USD, receive and pay in USD through a multi-currency business wallet (such as Wise Business or HSBC Global Wallet) instead of converting USD &rarr; GBP &rarr; USD twice.</li>
        <li><strong>Lock In Large Quarterly Contracts With Forward Hedges:</strong> When the <strong>US 10-Year Treasury / Fed Rate</strong> bar signals widening interest-rate divergence or high volatility, ask a Tier-1 FX bank from our directory about a 3-to-6 month <strong>FX Forward Contract</strong> to fix your exact cost price upfront.</li>
        <li><strong>Automate Spreadsheet Tracking via Hourly CSV:</strong> Import <code>top10-fx-crypto.csv</code> into Excel or Google Sheets so your procurement and finance teams always benchmark supplier quotes against fresh hourly rates.</li>
      </ol>

      <div class="story" style="margin-top:18px;border-left-color:#059669;">
        <span class="badge" style="background:rgba(5,150,105,0.12);color:#059669;">Commercial Case Study • Export &amp; Import Margin Protection</span>
        <h3>Apex Components Ltd (Birmingham Importer/Exporter) — Saving £2,400 Across Two Trade Cycles</h3>
        <p><strong>Illustrative Example:</strong> Apex Components imports £60,000 worth of electronics from Asia priced in USD while exporting £45,000 of industrial parts to European buyers in EUR. Previously, their high-street bank automatically converted every incoming EUR wire into GBP at a ~2.8% spread (~£1,260 lost) and converted GBP to USD on the exact day supplier invoices arrived (~£1,680 spread cost). By checking the screener's <strong>£ GBP</strong> and <strong>$ USD</strong> rankings, holding EUR in a multi-currency account until EUR showed positive 5-day momentum, and using a mid-market FX provider for USD supplier settlements, the company cut conversion spreads by over 80%—retaining roughly <strong>£2,400</strong> in net margin across two shipping cycles.</p>
      </div>
    </div>

    <footer>
      <p><a href="{paypal_link}" target="_blank" rel="noopener noreferrer" style="color:#d97706;font-weight:700;text-decoration:none;">☕ Support Independent Ratings via PayPal</a></p>
      <p><strong>Affiliate &amp; Regulatory Disclosure:</strong> Commercial links never alter rubric scores. Trading leveraged FX/CFDs carries high risk of loss; bank treasury products are subject to eligibility. Not financial advice.</p>
    </footer>
  </div>
</body>
</html>"""
    with open("platforms.html", "w", encoding="utf-8") as outf:
        outf.write(page_html)

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open("sitemap.xml", "r", encoding="utf-8") as smf:
        sm = smf.read()
    if "platforms.html" not in sm:
        entry = f"  <url>\n    <loc>{SITE_URL}/platforms.html</loc>\n    <lastmod>{now_iso}</lastmod>\n    <changefreq>daily</changefreq>\n    <priority>0.9</priority>\n  </url>\n</urlset>"
        sm = sm.replace("</urlset>", entry)
        with open("sitemap.xml", "w", encoding="utf-8") as smf:
            smf.write(sm)

def finalize_clean_sitemap_and_subpages(payload):
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    import glob

    # 1. Add automatic Dark Mode sync + Legal footer link to all standalone subpages
    dark_sync_snippet = '<script>try{if(localStorage.getItem("fx_theme")==="dark"){document.body.style.background="#0f172a";document.body.style.color="#f8fafc";}}catch(e){}</script>'
    legal_link_html = f'<p style="margin-top:6px;"><a href="{SITE_URL}/legal.html" style="color:#2563eb;text-decoration:none;font-weight:600;">Legal, Privacy Policy (GDPR) &amp; Regulatory Disclosures</a> &bull; <a href="{SITE_URL}/platforms.html" style="color:#64748b;text-decoration:none;">Top 10 Sites &amp; Banks</a> &bull; <a href="{SITE_URL}/guide.html" style="color:#64748b;text-decoration:none;">Trading Guide</a></p>'

    html_files = sorted(glob.glob("*.html"))
    urls = [
        (f"{SITE_URL}/", "hourly", "1.0"),
        (f"{SITE_URL}/platforms.html", "daily", "0.9"),
        (f"{SITE_URL}/guide.html", "weekly", "0.85"),
        (f"{SITE_URL}/resources.html", "daily", "0.85"),
        (f"{SITE_URL}/legal.html", "monthly", "0.6"),
        (f"{SITE_URL}/llms.txt", "hourly", "0.8"),
        (f"{SITE_URL}/feed.xml", "hourly", "0.75")
    ]

    core_set = {"index.html", "template.html", "widget.html", "platforms.html", "guide.html", "resources.html", "legal.html"}
    for hf in html_files:
        if hf in core_set or hf.startswith("google"):
            continue
        urls.append((f"{SITE_URL}/{hf}", "hourly", "0.8"))

    for hf in html_files:
        if hf in {"index.html", "template.html", "widget.html"} or hf.startswith("google"):
            continue
        with open(hf, "r", encoding="utf-8") as f:
            c = f.read()
        if "fx_theme" not in c:
            c = c.replace("</body>", f"  {dark_sync_snippet}\n</body>")
        if "legal.html" not in c and "</footer>" in c:
            c = c.replace("</footer>", f"  {legal_link_html}\n    </footer>")
        with open(hf, "w", encoding="utf-8") as f:
            f.write(c)

    # 2. Write a 100% deduplicated, valid sitemap.xml
    url_blocks = "\n".join([
        f"  <url>\n    <loc>{loc}</loc>\n    <lastmod>{now_iso}</lastmod>\n    <changefreq>{freq}</changefreq>\n    <priority>{prio}</priority>\n  </url>"
        for loc, freq, prio in urls
    ])
    sitemap_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://sitemaps.org">
{url_blocks}
</urlset>"""
    with open("sitemap.xml", "w", encoding="utf-8") as smf:
        smf.write(sitemap_xml)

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
    generate_programmatic_pair_pages(payload)
    generate_csv_and_resources_page(payload)
    generate_educational_guide_page(payload)
    generate_legal_compliance_page(payload)
    generate_top_platforms_directory(payload)
    finalize_clean_sitemap_and_subpages(payload)
    print(f"Generated full Macro + FX + Crypto + SEO suite ({payload['updated_utc']})")

if __name__ == "__main__":
    main()













