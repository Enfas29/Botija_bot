"""Classificação prudente dos instrumentos HIP-3 descobertos ao vivo.

O catálogo é uma ajuda de identificação, NÃO um inventário atual da Hyperliquid.
Mercados são sempre descobertos da API da exchange. O mesmo ticker pode ter
vários contratos/dexes, e o nome não prova equivalência à ação subjacente.
"""
from __future__ import annotations

from collections import Counter

# Referências de empresas estrangeiras (símbolos usados por mercados HIP-3).
# A ausência de um símbolo aqui nunca o remove do inventário; classifica como
# por verificar. Símbolo HIP-3 não é necessariamente o ticker na bolsa local.
INTERNATIONAL_COMPANIES = {
    "SMSN": "Samsung Electronics",
    "SKHX": "SK Hynix",
    "SKHY": "SK Hynix",
    "SOFTBANK": "SoftBank Group",
    "HYUNDAI": "Hyundai Motor",
    "KIOXIA": "Kioxia Holdings",
    "IBIDEN": "Ibiden",
    "TENCENT": "Tencent Holdings",
    "RELIANCE": "Reliance Industries",
    "CATL": "Contemporary Amperex Technology (CATL)",
    "CAMBRICON": "Cambricon Technologies",
    "AMEC": "Advanced Micro-Fabrication Equipment",
    "INNOLIGHT": "InnoLight",
    "GIGADEV": "GigaDevice Semiconductor",
    "H100": "H100 Group",
    "KSTR": "",  # ETF, prevalece NON_EQUITY
}

# Símbolos de bolsa de referência documentados para verificar através
# do perfil Finnhub; se o perfil não corresponder, não os usamos em sinais.
# São candidatos a validar, não declarações de cobertura da API Finnhub.
INTERNATIONAL_REPORTING_CANDIDATES = {
    "SMSN": "005930.KS", "SKHX": "000660.KS", "SKHY": "000660.KS",
    "SOFTBANK": "9984.T", "HYUNDAI": "005380.KS",
    "KIOXIA": "285A.T", "IBIDEN": "4062.T",
    "TENCENT": "0700.HK", "RELIANCE": "RELIANCE.NS",
}

# Não confundir o nome de um contrato com uma ação ordinária de uma empresa.
# Estes símbolos podem representar índices, ETFs, matérias-primas ou FX.
NON_EQUITY = {
    "SP500", "XYZ100", "USAR", "JP225", "KR200", "IBOV", "NIFTY",
    "NQ", "SPX", "NDX", "DXY", "VIX", "VOL", "DRAM", "TOTAL2",
    "EWJ", "EWY", "EWZ", "EWT", "KORU", "KSTR",
    "SMH", "SOXL", "SOXS", "XLE", "TLT", "XBI", "TQQQ",
    "MUU", "SNXX", "MAGS", "LYTE", "URNM", "NCLD",
    "GOLD", "SILVER", "CL", "BRENTOIL", "NATGAS", "TTF",
    "COPPER", "PLATINUM", "PALLADIUM", "ALUMINIUM",
    "CORN", "WHEAT", "URANIUM", "HO",
    "EUR", "JPY", "GBP", "KRW", "USD", "EURUSD", "BTC", "ETH",
    "SOL", "HYPE",
    "STRC",  # Preferred security, not ordinary common stock.
}

# Contratos que representam avaliações pré-IPO/empresas privadas, não
# necessariamente ações negociadas em bolsa com EPS trimestral comparável.
PREIPO_OR_SPECIAL = {
    "OAI", "ANT", "ANTH", "SPCX", "OURA", "UNITREE", "SHEIN", "CBRS",
    "JIO", "CXMT", "YMTC",
}

def classify_hip3_markets(markets, us_stock_directory):
    """Acrescenta metadados; nunca elimina os mercados não reconhecidos.

    Papel: só tentar as operações fictícias em ações identificadas nos EUA
    cuja equivalência do contrato ainda precisa de validação de origem.
    Empresas internacionais são monitorizadas, mas só negociáveis em papel
    com consenso ponto-no-tempo e símbolo financeiro confirmado.
    """
    for market in markets:
        ticker = str(market.get("ticker") or "").upper()
        company = us_stock_directory.get(ticker)
        if ticker in NON_EQUITY:
            kind, name, exchange, basis, eligible = (
                "OUTRO_ATIVO", "", "", "exclusao_tipo", False)
        elif ticker in PREIPO_OR_SPECIAL:
            kind, name, exchange, basis, eligible = (
                "PRE_IPO_OU_ESPECIAL", "", "", "contrato_especial", False)
        elif company:
            kind, name, exchange, basis, eligible = (
                "ACAO_EUA", str(company["company"]), str(company["listing"]),
                "ticker_bolsa_eua", True)
        elif ticker in INTERNATIONAL_COMPANIES and INTERNATIONAL_COMPANIES[ticker]:
            kind, name, exchange, basis, eligible = (
                "ACAO_INTERNACIONAL", INTERNATIONAL_COMPANIES[ticker],
                "FORA_EUA", "catalogo_referencia", False)
        else:
            kind, name, exchange, basis, eligible = (
                "NAO_IDENTIFICADO", "", "", "identidade_pendente", False)
        market.update({
            "company": name, "listing": exchange,
            "asset_class": kind, "identity_basis": basis,
            "paper_eligible": eligible,
            # Até validar o identificador de bolsa local e a cobertura
            # Finnhub, não associar resultados de outro ticker por suposição.
            "earnings_symbol": ticker if kind == "ACAO_EUA" else "",
            "reporting_candidate": (
                INTERNATIONAL_REPORTING_CANDIDATES.get(ticker, "")
                if kind == "ACAO_INTERNACIONAL" else ""
            ),
        })
    return markets


def coverage_summary(markets):
    classes = Counter(m.get("asset_class", "NAO_IDENTIFICADO") for m in markets)
    tracked = {m["ticker"] for m in markets if m.get("company")}
    foreign = {m["ticker"] for m in markets
               if m.get("asset_class") == "ACAO_INTERNACIONAL"}
    unknown = {m["coin"] for m in markets
               if m.get("asset_class") == "NAO_IDENTIFICADO"}
    return {
        "hip3_contracts": len(markets),
        "stock_contracts": classes.get("ACAO_EUA", 0) +
                           classes.get("ACAO_INTERNACIONAL", 0),
        "unique_companies_by_ticker": len(tracked),
        "international_tickers": len(foreign),
        "unknown_contracts": len(unknown),
        "special_contracts": classes.get("PRE_IPO_OU_ESPECIAL", 0),
        "other_contracts": classes.get("OUTRO_ATIVO", 0),
    }


def coverage_rows(markets, observed_at):
    return [
        {
            "observado_utc": observed_at,
            "contrato_hip3": m.get("coin", ""),
            "dex": m.get("dex", ""),
            "ticker": m.get("ticker", ""),
            "empresa": m.get("company", ""),
            "classe": m.get("asset_class", "NAO_IDENTIFICADO"),
            "bolsa": m.get("listing", ""),
            "criterio_identidade": m.get("identity_basis", ""),
            "estimativas_finnhub": m.get("earnings_symbol", ""),
            "candidato_simbolo_bolsa": m.get("reporting_candidate", ""),
            "simulacao_permitida": "SIM" if m.get("paper_eligible") else "NAO",
            "volume_24h_em_colateral": m.get("volume24", 0),
            "colateral_usdc": "SIM" if m.get("usdc") else "NAO",
        } for m in markets
    ]
