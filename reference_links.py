"""Referências de pesquisa para conferência humana de sinais Botija.

Não extrai valores de terceiros. O Yahoo/Investing/TradingView são links
para consulta; cotações usadas em simulação vêm da Hyperliquid.
"""
from __future__ import annotations

import re
from urllib.parse import quote, urlsplit

TICKER = re.compile(r"^[A-Z][A-Z0-9.\-]{0,11}$")


def links_for_company(ticker, listing="", website=None, cik=None):
    ticker = str(ticker).strip().upper()
    if not TICKER.fullmatch(ticker):
        raise ValueError("Símbolo de empresa inválido")
    yahoo_ticker = ticker.replace(".", "-")
    code = quote(ticker, safe="")
    yahoo_code = quote(yahoo_ticker, safe="-")
    if listing == "NASDAQ":
        tv_symbol = f"NASDAQ:{ticker}"
    else:
        tv_symbol = ticker  # procurar e confirmar a bolsa manualmente
    links = {
        "sec_cik": "",
        "sec": "https://www.sec.gov/edgar/search/",
        "company_website": "",
        "yahoo_analysts": f"https://finance.yahoo.com/quote/{yahoo_code}/analysis/",
        "investing_search": f"https://www.investing.com/search/?q={code}",
        "tradingview_chart": "https://www.tradingview.com/chart/?symbol="
                              + quote(tv_symbol, safe=""),
    }
    if cik is not None:
        try:
            index = int(cik)
        except (ValueError, TypeError):
            index = 0
        if 0 < index < 10**10:
            links["sec_cik"] = f"{index:010d}"
            links["sec"] = ("https://www.sec.gov/edgar/browse/?CIK="
                            + links["sec_cik"])
    if website:
        parsed = urlsplit(str(website))
        host = (parsed.hostname or "").lower().strip(".")
        if (parsed.scheme == "https" and host and "." in host
                and parsed.username is None and parsed.password is None
                and not host.endswith((".local", ".internal"))):
            links["company_website"] = str(website)
    return links


def research_rows(markets, cache):
    official = cache.get("official_sources") or {}
    if not isinstance(official, dict):
        official = {}
    mapping = (official.get("sec_ticker_map") or {}).get("tickers") or {}
    profiles = official.get("profiles") or {}
    out = []
    for market in markets:
        ticker = str(market.get("ticker") or "").upper()
        company = market.get("company") or ""
        if not company or not TICKER.fullmatch(ticker):
            continue
        cik = (mapping.get(ticker) or {}).get("cik")
        website = (profiles.get(ticker) or {}).get("website")
        refs = links_for_company(ticker, market.get("listing", ""), website, cik)
        out.append({
            "mercado_hip3": market.get("coin", ""),
            "empresa": company,
            "ticker": ticker,
            "bolsa_identificada": market.get("listing", ""),
            **refs,
        })
    return out


def telegram_links(ticker, listing, cache):
    """Links para rever hipóteses manualmente; sem confundir ticker com HIP-3."""
    stub = {"ticker": ticker, "listing": listing, "company": "Empresa", "coin": ""}
    rows = research_rows([stub], cache)
    if not rows:
        return ""
    d = rows[0]
    result = []
    if d.get("company_website"):
        result.append("Site da empresa: " + d["company_website"])
    result.extend([
        "Documentos SEC: " + d["sec"],
        "Analistas Yahoo: " + d["yahoo_analysts"],
        "Resultados Investing (pesquisa): " + d["investing_search"],
        "TradingView (ação, confirmar bolsa): " + d["tradingview_chart"],
    ])
    return "\n".join(result)
