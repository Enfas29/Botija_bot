"""Classificação prudente dos instrumentos HIP-3 descobertos ao vivo.

O catálogo é uma ajuda de identificação, NÃO um inventário atual da Hyperliquid.
Mercados são sempre descobertos da API da exchange. O mesmo ticker pode ter
vários contratos/dexes, e o nome não prova equivalência à ação subjacente.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
import re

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


def _name_parts(value):
    norm = re.sub(r"[^a-z0-9 ]", " ", str(value or "").lower())
    skip = {"co", "inc", "ltd", "corp", "corporation", "company", "limited"}
    return [word for word in norm.split() if word not in skip]


def profile_identifies_company(candidate, expected_name, profile):
    """Só autoriza mapeamento quando o fornecedor identifica ticker e nome."""
    if not isinstance(profile, dict):
        return False
    if str(profile.get("ticker") or "").upper() != candidate.upper():
        return False
    expected = _name_parts(expected_name)
    actual = _name_parts(profile.get("name"))
    if not expected or not actual:
        return False
    # Título comercial pode conter os sufixos Inc, Group, Holding etc.;
    # exige o nome principal, não apenas uma palavra genérica.
    return actual[:min(2, len(expected))] == expected[:min(2, len(expected))]


def validate_international_reporting(markets, cache, fetch_profile, moment=None):
    """Valida símbolo internacional antes de consultar calendário/abrir paper.

    Nenhum símbolo é automaticamente assumido. Guarda apenas a aprovação,
    nunca um segredo Finnhub. As consultas ficam limitadas a uma por dia
    por ticker com falha, e a uma por semana em caso de sucesso.
    """
    now_utc = moment or datetime.now(timezone.utc)
    mapping = cache.setdefault("international_reporting_validations", {})
    candidates = {
        m["ticker"]: (m.get("reporting_candidate"), m.get("company"))
        for m in markets if m.get("asset_class") == "ACAO_INTERNACIONAL"
        and m.get("reporting_candidate")
    }
    for ticker, (candidate, company) in candidates.items():
        entry = mapping.get(ticker) or {}
        try:
            last = datetime.fromisoformat(entry["checked_at"])
            last = last if last.tzinfo else last.replace(tzinfo=timezone.utc)
            fresh = (now_utc - last) < timedelta(
                days=7 if entry.get("valid") else 1
            )
        except (KeyError, TypeError, ValueError):
            fresh = False
        if not fresh:
            try:
                profile = fetch_profile(candidate)
            except Exception:
                profile = None
            good = profile_identifies_company(candidate, company, profile)
            mapping[ticker] = {
                "candidate": candidate, "valid": good,
                "checked_at": now_utc.isoformat()
            }
        else:
            good = bool(entry.get("valid") and entry.get("candidate") == candidate)
        if good:
            for market in markets:
                if market.get("ticker") == ticker and market.get("asset_class") == "ACAO_INTERNACIONAL":
                    market["earnings_symbol"] = candidate
                    market["paper_eligible"] = True
                    market["identity_basis"] = "perfil_finnhub_verificado"
    return {
        "foreign_checked": len(candidates),
        "foreign_validated": sum(
            bool(mapping.get(ticker, {}).get("valid")) for ticker in candidates
        )
    }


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
