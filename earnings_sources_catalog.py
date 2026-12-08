"""Catálogo auditável das fontes dos emitentes negociados em HIP-3.

A presença de uma empresa na Hyperliquid NÃO implica que a Hyperliquid
publique os seus relatórios ou que exista consenso disponível gratuitamente.
Uma página IR só é 'confirmada' se constar do catálogo verificado por humano.
Os restantes URLs são apenas pistas/fonte regulatória a conferir.
"""
from __future__ import annotations

from collections import Counter
from urllib.parse import quote

# Páginas primárias confirmadas na documentação oficial das empresas.
# Não alargar por adivinhação de URLs /investor-relations.
VERIFIED_IR = {
    "AMD": {
        "results": "https://ir.amd.com/financial-information/financial-results",
        "press": "https://ir.amd.com/news-events/press-releases",
        "label": "AMD Investor Relations",
    },
    "NVDA": {
        "results": "https://investor.nvidia.com/financial-info/financial-reports/",
        "press": "https://investor.nvidia.com/news/",
        "label": "NVIDIA Investor Relations",
    },
    "AAPL": {
        "results": "https://investor.apple.com/investor-relations/default.aspx",
        "press": "https://investor.apple.com/investor-relations/default.aspx",
        "label": "Apple Investor Relations",
    },
}
REGULATORS = {
    "US": ("SEC EDGAR", "https://www.sec.gov/edgar/search/", "America/New_York"),
    "KR": ("OpenDART", "https://opendart.fss.or.kr/", "Asia/Seoul"),
    "HK": ("HKEXnews", "https://www.hkexnews.hk/", "Asia/Hong_Kong"),
    "JP": ("JPX TDnet", "https://www.jpx.co.jp/english/listing/disclosure/index.html", "Asia/Tokyo"),
    "IN": ("Regulador / bolsa a validar", "", "Asia/Kolkata"),
}


def market_region(market):
    ticker = str(market.get("earnings_symbol") or market.get("reporting_candidate") or "").upper()
    if market.get("listing") in ("NASDAQ", "OUTRA_USA"):
        return "US"
    for suffix, region in ((".KS", "KR"), (".KQ", "KR"), (".HK", "HK"),
                           (".T", "JP"), (".NS", "IN"), (".BO", "IN")):
        if ticker.endswith(suffix):
            return region
    return "UNKNOWN"


def build_source_registry(markets, cache, calendar=None, sec_active=False):
    """Um registo por empresa, mesmo quando várias DEX listam o mesmo símbolo."""
    official = cache.get("official_sources") or {}
    profiles = official.get("profiles") or {}
    feeds = official.get("feeds") or {}
    sec_map = (official.get("sec_ticker_map") or {}).get("tickers") or {}
    rows = []
    used = set()
    for market in sorted(markets, key=lambda x: str(x.get("ticker") or "")):
        ticker = str(market.get("ticker") or "").upper()
        company = str(market.get("company") or "")
        if not ticker or not company or ticker in used:
            continue
        used.add(ticker)
        financial = str(market.get("earnings_symbol") or "")
        region = market_region(market)
        regname, regurl, tz = REGULATORS.get(region, (
            "Regulador por identificar", "", "FUSO_POR_CONFIRMAR"))
        ir = VERIFIED_IR.get(ticker) if region == "US" else None
        lookup = financial or ticker
        profile = profiles.get(lookup) or profiles.get(ticker) or {}
        feed = feeds.get(ticker) or {}
        website = str(profile.get("website") or "")
        feed_url = str(feed.get("url") or "")
        cik = (sec_map.get(ticker) or {}).get("cik")
        if cik and region == "US":
            regurl = "https://www.sec.gov/edgar/browse/?CIK=" + str(cik).zfill(10)
        if ir:
            status = "PAGINA_RESULTADOS_IR_CONFIRMADA"
        elif feed_url:
            status = "FEED_EMPRESARIAL_LOCALIZADO_IR_NAO_CONFIRMADA"
        elif website:
            status = "SITE_EMPRESA_IDENTIFICADO_IR_PENDENTE"
        else:
            status = "FONTE_DIRETA_POR_IDENTIFICAR"
        reports = list((calendar or {}).get(financial, []))
        future = sorted(
            [x for x in reports if not x.get("eps_actual") and not x.get("rev_actual")],
            key=lambda x: str(x.get("date") or "9999")
        )
        rows.append({
            "empresa": company,
            "ticker_hip3": ticker,
            "simbolo_financeiro": financial,
            "classe": market.get("asset_class", ""),
            "mercados_hip3": ",".join(sorted({
                str(m.get("coin") or "") for m in markets if m.get("ticker") == ticker
            })),
            "regiao": region,
            "fuso_publicacao": tz,
            "pagina_resultados_ir": ir["results"] if ir else "",
            "pagina_comunicados_ir": ir["press"] if ir else "",
            "fonte_pagina_ir": ir["label"] if ir else "",
            "site_empresa_perfil_finnhub": website,
            "feed_empresarial_descoberto": feed_url,
            "fonte_regulatoria": regname,
            "url_regulador": regurl,
            "sec_ativa": bool(sec_active) if region == "US" else None,
            "fonte_consenso_automatico": "Finnhub (conforme plano e cobertura)",
            "url_pesquisa_analistas": (
                "https://finance.yahoo.com/quote/"
                + quote((financial or ticker).replace(".", "-"), safe="-") + "/analysis/"
            ),
            "proximos_resultados_finnhub": str(future[0].get("date") or "") if future else "",
            "estado_cobertura": status,
            "relatorio_pdf_extraido": False,
            "guidance_extraido_automaticamente": False,
        })
    return rows


def summary(rows):
    statuses = Counter(x["estado_cobertura"] for x in rows)
    regions = Counter(x["regiao"] for x in rows)
    return {
        "empresas_no_catalogo": len(rows),
        "paginas_resultados_ir_confirmadas": statuses["PAGINA_RESULTADOS_IR_CONFIRMADA"],
        "feed_empresarial_localizado_sem_ir": statuses["FEED_EMPRESARIAL_LOCALIZADO_IR_NAO_CONFIRMADA"],
        "somente_site_empresa": statuses["SITE_EMPRESA_IDENTIFICADO_IR_PENDENTE"],
        "sem_fonte_direta": statuses["FONTE_DIRETA_POR_IDENTIFICAR"],
        "regioes": dict(regions),
        "relatorios_com_extracao_automatica": 0,
    }
