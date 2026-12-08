"""Botija: monitor de empresas em mercados HIP-3 da Hyperliquid.

Apenas pesquisa, CSV e Telegram. Nunca envia ordens, não contém carteira
nem acessa fundos. Sinais são hipóteses de estudo, não previsões garantidas.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import math
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

from paper_wallet import PaperWallet
from earnings_clock import scheduled_label, watch_window, record_first_observation
from earnings_verification import (
    guidance_for_event, load_guidance_file, official_info, parse_stamp,
)
from earnings_sources_catalog import build_source_registry, summary as source_coverage
from official_sources import monitor_companies
from reference_links import research_rows, telegram_links
from stock_universe import (
    classify_hip3_markets, coverage_rows, coverage_summary,
    validate_international_reporting,
)

load_dotenv()
LOG = logging.getLogger("botija")
UTC = timezone.utc
ROOT = Path(os.getenv("DATA_DIR", "data"))
ROOT.mkdir(parents=True, exist_ok=True)
CACHE = ROOT / "cache.json"
API_HL = "https://api.hyperliquid.xyz/info"
API_FINNHUB = "https://finnhub.io/api/v1"
SYM = re.compile(r"^[A-Z][A-Z0-9.\-]{0,11}$")
FINANCIAL_SYM = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,19}$")
NASDAQ = {
    "NASDAQ": "https://www.nasdaqtrader.com/dynamic/symdir/nasdaqlisted.txt",
    "OUTRAS": "https://www.nasdaqtrader.com/dynamic/symdir/otherlisted.txt",
}
EXCLUDED = ("WARRANT", " ETF", "RIGHTS", "PREFERRED", "DEPOSITARY SHARES", " ETN", " NOTES DUE ")
session = requests.Session()
session.headers.update({"User-Agent": "Botija-HIP3-Research/0.1"})


def now():
    return datetime.now(UTC)


def number(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return default


def setting(name, default, minimum, maximum):
    return min(max(number(os.getenv(name), default), minimum), maximum)


def timestamp(value):
    try:
        dt = datetime.fromisoformat(value)
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


def read_cache():
    try:
        data = json.loads(CACHE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_cache(cache):
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    tmp.replace(CACHE)


def write_csv(filename, fields, records):
    dest = ROOT / filename
    tmp = dest.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)
    tmp.replace(dest)


def json_request(method, url, label, **kwargs):
    """Erros omitidos deliberadamente: URLs de Telegram contêm segredos."""
    for attempt in range(3):
        try:
            r = session.request(method, url, timeout=16, **kwargs)
            if r.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(2 ** attempt + 1)
                continue
            if not r.ok:
                raise RuntimeError(f"{label}: HTTP {r.status_code}")
            return r.json()
        except (requests.RequestException, ValueError):
            if attempt == 2:
                raise RuntimeError(f"{label}: falha de ligação ou formato") from None
            time.sleep(attempt + 1)
    raise RuntimeError(f"{label}: API indisponível")


def hl(body):
    return json_request("POST", API_HL, "Hyperliquid", json=body)


def discover_markets():
    """Inventaria todos os mercados HIP-3 acessíveis à API, mesmo não-acções."""
    dexs = hl({"type": "perpDexs"})
    if not isinstance(dexs, list):
        raise RuntimeError("Hyperliquid: lista de DEX inesperada")
    results, failed = [], []
    for dex in dexs:
        if not isinstance(dex, dict) or not dex.get("name"):
            continue
        name = dex["name"]
        try:
            raw = hl({"type": "metaAndAssetCtxs", "dex": name})
            if not isinstance(raw, list) or len(raw) != 2:
                raise RuntimeError("resposta inválida")
            meta, contexts = raw
            assets = meta.get("universe", [])
            if not isinstance(assets, list) or len(assets) != len(contexts):
                raise RuntimeError("ativos e preços não correspondem")
            for asset, ctx in zip(assets, contexts):
                if not isinstance(asset, dict) or not isinstance(ctx, dict) or asset.get("isDelisted"):
                    continue
                raw_coin = str(asset.get("name", ""))
                ticker = raw_coin.split(":")[-1].upper()
                if not SYM.fullmatch(ticker):
                    continue
                coin = raw_coin if raw_coin.startswith(name + ":") else f"{name}:{ticker}"
                results.append({
                    "dex": name, "coin": coin, "ticker": ticker,
                    "mark": number(ctx.get("markPx")),
                    "volume24": number(ctx.get("dayNtlVlm")),
                    "funding": number(ctx.get("funding")),
                    "max_leverage": int(number(asset.get("maxLeverage"), 1)),
                    "usdc": meta.get("collateralToken") == 0,
                    "listing": "", "company": "",
                })
        except (RuntimeError, ValueError, TypeError) as exc:
            failed.append(name)
            LOG.warning("DEX %s indisponível: %s", name, exc)
        time.sleep(0.12)
    return results, failed


def parse_symbols(text, source):
    out = {}
    for row in csv.DictReader(io.StringIO(text), delimiter="|"):
        ticker = (row.get("Symbol") if source == "NASDAQ" else row.get("ACT Symbol")) or ""
        ticker = ticker.strip().upper()
        company = (row.get("Security Name") or "").strip()
        if not SYM.fullmatch(ticker) or not company:
            continue
        if row.get("ETF") != "N" or row.get("Test Issue") != "N":
            continue
        if any(term in company.upper() for term in EXCLUDED):
            continue
        out[ticker] = {
            "listing": "NASDAQ" if source == "NASDAQ" else "OUTRA_USA",
            "company": company,
        }
    return out


def symbols(cache):
    saved = cache.get("symbols", {})
    last = timestamp(saved.get("at"))
    if last and now() - last < timedelta(hours=24):
        return saved.get("values", {})
    data = {}
    for source, url in NASDAQ.items():
        try:
            response = session.get(url, timeout=18)
            if not response.ok:
                raise RuntimeError(f"HTTP {response.status_code}")
            data.update(parse_symbols(response.text, source))
        except (requests.RequestException, RuntimeError) as exc:
            LOG.warning("Diretório oficial %s indisponível: %s", source, type(exc).__name__)
    if data:
        cache["symbols"] = {"at": now().isoformat(), "values": data}
        return data
    if last and now() - last < timedelta(days=7):
        LOG.warning("A utilizar diretório antigo em cache")
        return saved.get("values", {})
    return {}


def earnings(cache, api_key, force_refresh=False):
    """O calendário é dependente do plano Finnhub; sem acesso não inventa eventos.

    force_refresh é usado só na vigilância dos períodos BMO/AMC/DMH.
    """
    saved = cache.get("earnings", {})
    last = timestamp(saved.get("at"))
    if not force_refresh and last and now() - last < timedelta(
            minutes=setting("EARNINGS_CACHE_MIN", 15, 5, 120)):
        return saved.get("events", {})
    if not api_key:
        LOG.warning("Sem chave Finnhub: só inventário HIP-3")
        return {}
    today = now().date()
    params = {
        "from": (today - timedelta(days=15)).isoformat(),
        "to": (today + timedelta(days=45)).isoformat(),
        "international": "true" if os.getenv("FINNHUB_INTERNATIONAL", "1") == "1"
        else "false", "token": api_key,
    }
    try:
        try:
            raw = json_request("GET", API_FINNHUB + "/calendar/earnings",
                               "Finnhub/calendário", params=params)
            coverage = "internacional" if params["international"] == "true" else "eua"
        except RuntimeError as err:
            if params["international"] != "true":
                raise
            LOG.warning("Calendário internacional inacessível: %s; a tentar EUA", err)
            params["international"] = "false"
            raw = json_request("GET", API_FINNHUB + "/calendar/earnings",
                               "Finnhub/calendário EUA", params=params)
            coverage = "eua"
        items = raw.get("earningsCalendar", []) if isinstance(raw, dict) else None
        if not isinstance(items, list):
            raise RuntimeError("Finnhub/calendário: formato inesperado")
        grouped = {}
        for row in items:
            if not isinstance(row, dict):
                continue
            ticker = str(row.get("symbol") or "").upper()
            day = str(row.get("date") or "")[:10]
            if not FINANCIAL_SYM.fullmatch(ticker) or not day:
                continue
            grouped.setdefault(ticker, []).append({
                "date": day, "hour": row.get("hour") or "não confirmada",
                "eps_actual": row.get("epsActual"), "eps_est": row.get("epsEstimate"),
                "rev_actual": row.get("revenueActual"), "rev_est": row.get("revenueEstimate"),
            })
        cache["earnings"] = {
            "at": now().isoformat(), "events": grouped,
            "coverage": coverage, "events_count": sum(map(len, grouped.values()))
        }
        return grouped
    except RuntimeError as exc:
        LOG.warning("%s; sem resultados não existem sinais", exc)
        if last and now() - last < timedelta(hours=36):
            return saved.get("events", {})
        return {}


def snapshot_consensus_before_release(cache, calendar, today):
    """Guarda estimativas antes do dia do anúncio, evitando hindsight.

    As previsões são só uma aproximação da fonte Finnhub. Não substituem
    o histórico autenticado do futuro site de analistas.
    """
    stored = cache.setdefault("pre_release_estimates", {})
    for ticker, reports in calendar.items():
        for report in reports:
            if not isinstance(report, dict):
                continue
            try:
                announcement = date.fromisoformat(report["date"])
                eps = float(report.get("eps_est"))
                revenue = float(report.get("rev_est"))
                if not (math.isfinite(eps) and math.isfinite(revenue)):
                    continue
                if eps == 0 or revenue == 0:
                    continue
            except (ValueError, KeyError, TypeError, OverflowError):
                continue
            if (announcement > today
                    and report.get("eps_actual") is None
                    and report.get("rev_actual") is None):
                key = f"{ticker}:{announcement.isoformat()}"
                stored.setdefault(key, {
                    "eps_est": eps, "rev_est": revenue,
                    "captured_at": now().isoformat(),
                    "source": "finnhub",
                })
    # Retenção suficiente para auditoria de vários ciclos trimestrais.
    for key in list(stored):
        try:
            event_day = date.fromisoformat(key.rsplit(":", 1)[-1])
        except ValueError:
            del stored[key]
            continue
        if (today - event_day).days > 365:
            del stored[key]
    return stored


def report_with_prior_consensus(report, ticker, stored):
    """Só compara se as duas estimativas foram guardadas antes do dia."""
    if report is None:
        return None
    key = f"{ticker}:{report.get('date', '')}"
    previous = stored.get(key)
    if not isinstance(previous, dict):
        return None
    stamp = timestamp(previous.get("captured_at"))
    try:
        event_day = date.fromisoformat(report["date"])
    except (ValueError, KeyError, TypeError):
        return None
    if stamp is None or stamp.date() >= event_day:
        return None
    return {
        **report, "eps_est": previous["eps_est"], "rev_est": previous["rev_est"],
        "consensus_captured_at": previous["captured_at"],
    }


def relevant_dates(items, today):
    recent = future = None
    for row in items:
        try:
            d = date.fromisoformat(row["date"])
        except (ValueError, KeyError, TypeError):
            continue
        if 0 <= (today - d).days <= 7 and (row.get("eps_actual") is not None or row.get("rev_actual") is not None):
            if recent is None or d > date.fromisoformat(recent["date"]):
                recent = row
        if 0 <= (d - today).days <= 5 and row.get("eps_actual") is None and row.get("rev_actual") is None:
            if future is None or d < date.fromisoformat(future["date"]):
                future = row
    return recent, future


def analysts(cache, api_key, ticker):
    saved = cache.setdefault("analysts", {}).get(ticker, {})
    last = timestamp(saved.get("at"))
    if last and now() - last < timedelta(hours=24 if saved.get("value") else 2):
        return saved.get("value")
    if not api_key:
        return None
    try:
        payload = json_request("GET", API_FINNHUB + "/stock/recommendation",
                               "Finnhub/analistas", params={"symbol": ticker, "token": api_key})
        if not isinstance(payload, list):
            raise RuntimeError("Finnhub/analistas: formato inesperado")
        valid = [item for item in payload if isinstance(item, dict)]
        value = sorted(valid, key=lambda x: str(x.get("period", "")), reverse=True)
        picked = value[0] if value else None
    except RuntimeError as exc:
        LOG.warning("Analistas %s: %s", ticker, exc)
        picked = None
    cache["analysts"][ticker] = {"at": now().isoformat(), "value": picked}
    return picked


def surprise(actual, estimate):
    if actual is None or estimate is None:
        return 0, None
    try:
        actual, estimate = float(actual), float(estimate)
    except (TypeError, ValueError, OverflowError):
        return 0, None
    if not math.isfinite(actual) or not math.isfinite(estimate) or abs(estimate) < 1e-8:
        return 0, None
    percentage = (actual - estimate) / abs(estimate) * 100
    return (1 if percentage > 1 else -1 if percentage < -1 else 0), percentage


def analyst_score(value):
    if not value:
        return 0, "sem consenso"
    try:
        age = (now().date() - date.fromisoformat(str(value.get("period", ""))[:10])).days
        if age < -35 or age > 90:
            return 0, "consenso desatualizado"
    except ValueError:
        return 0, "data do consenso inválida"
    positive = int(number(value.get("strongBuy"))) + int(number(value.get("buy")))
    negative = int(number(value.get("strongSell"))) + int(number(value.get("sell")))
    total = positive + negative + int(number(value.get("hold")))
    if total < 3:
        return 0, "poucos analistas"
    ratio = (positive - negative) / total
    return (1 if ratio >= .45 else -1 if ratio <= -.3 else 0), f"{total} classificações"


def assess(market, report, recommendation, min_volume):
    rating, explanation = analyst_score(recommendation)
    if report is None:
        return "SEM_RELATORIO", 0, None, None, explanation
    eps_score, eps_pct = surprise(report.get("eps_actual"), report.get("eps_est"))
    rev_score, rev_pct = surprise(report.get("rev_actual"), report.get("rev_est"))
    # A recomendação BUY/SELL não é uma estimativa de faturação ou EPS.
    # Não altera o lado da posição: exigem-se DUAS surpresas concordantes.
    score = eps_score + rev_score
    if eps_pct is None or rev_pct is None:
        label = "SEM_COMPARACAO"
    elif market["volume24"] < min_volume or market["mark"] <= 0 or not market["usdc"]:
        label = "RISCO_LIQUIDEZ_OU_COLATERAL"
    elif eps_score == 1 and rev_score == 1:
        label = "OBSERVAR_LONG"
    elif eps_score == -1 and rev_score == -1:
        label = "OBSERVAR_SHORT"
    else:
        label = "DADOS_MISTOS_OU_EM_LINHA"
    return label, score, eps_pct, rev_pct, explanation


def l2book(coin, max_spread):
    raw = hl({"type": "l2Book", "coin": coin})
    if not isinstance(raw, dict):
        return None
    levels = raw.get("levels")
    if not isinstance(levels, list) or len(levels) != 2 or not levels[0] or not levels[1]:
        return None
    bid, ask = number(levels[0][0].get("px")), number(levels[1][0].get("px"))
    ms = number(raw.get("time"))
    seconds_old = now().timestamp() - ms / 1000 if ms else 1e9
    if bid <= 0 or ask < bid or not 0 <= seconds_old <= 10:
        return None
    spread = (ask - bid) * 200 / (ask + bid)
    if spread > max_spread:
        return None
    return {"bid": bid, "ask": ask, "spread": spread,
            "at": datetime.fromtimestamp(ms / 1000, tz=UTC).isoformat()}


def risk_example(entry, direction, balance=1000, leverage=2,
                 risk_pct=.5, stop_pct=2, take_pct=4, max_margin_pct=10):
    if entry <= 0 or balance <= 0 or leverage <= 0 or stop_pct <= 0:
        raise ValueError("Parâmetros de risco inválidos")
    notional = min(balance * risk_pct / stop_pct, balance * max_margin_pct / 100 * leverage)
    sign = 1 if direction == "LONG" else -1
    return {
        "entry": entry, "margin": notional / leverage, "notional": notional,
        "stop": entry * (1 - sign * stop_pct / 100),
        "take": entry * (1 + sign * take_pct / 100),
        "loss": notional * stop_pct / 100,
        "gain": notional * take_pct / 100,
    }


def notify(text):
    token = os.getenv("TELEGRAM_TOKEN", "").strip()
    chat = os.getenv("CHAT_ID", "").strip()
    if not token or not chat:
        return False
    try:
        response = json_request("POST", "https://api.telegram.org/bot" + token + "/sendMessage",
                                "Telegram", data={"chat_id": chat, "text": text[:3900]})
        return isinstance(response, dict) and response.get("ok", False) is True
    except RuntimeError as exc:
        LOG.warning("Telegram: %s", exc)
        return False


def notify_once(cache, key, text):
    sent = cache.setdefault("sent", {})
    if key not in sent and notify(text):
        sent[key] = now().isoformat()
        return True
    return False


def run_cycle(cache, paper=None):
    scan_time = now()
    max_spread_exit = setting("PAPER_MAX_EXIT_SPREAD_PCT", 5, .2, 50)
    if paper is not None:
        def paper_quote(coin):
            try:
                return l2book(coin, max_spread_exit)
            except RuntimeError as exc:
                LOG.warning("Cotação para fecho virtual %s indisponível: %s", coin, exc)
                return None

        closed = paper.update_open_positions(paper_quote)
        if closed:
            LOG.info("Fechos virtuais nesta ronda: %d", len(closed))
    markets, failed = discover_markets()
    if not markets:
        raise RuntimeError("Nenhum mercado HIP-3 disponível")
    directory = symbols(cache)
    finnhub_key = os.getenv("FINNHUB_API_KEY", "").strip()
    classify_hip3_markets(markets, directory)
    if finnhub_key:
        def foreign_profile(symbol):
            profile = json_request(
                "GET", API_FINNHUB + "/stock/profile2", "Finnhub/perfil",
                params={"symbol": symbol, "token": finnhub_key}
            )
            time.sleep(.65)
            return profile
        foreign_validation = validate_international_reporting(
            markets, cache, foreign_profile)
    else:
        foreign_validation = {"foreign_checked": 0, "foreign_validated": 0}
    coverage = coverage_summary(markets)
    write_csv("mercados_hip3.csv", list(markets[0]), markets)
    detailed = coverage_rows(markets, scan_time.isoformat())
    if detailed:
        write_csv("cobertura_hip3.csv", list(detailed[0]), detailed)
    matching = [m for m in markets if m["company"]]
    domestic = sorted({
        m["earnings_symbol"] for m in matching
        if m.get("asset_class") == "ACAO_EUA" and m.get("earnings_symbol")
    })
    cache["us_watch_symbols"] = domestic
    calendar = earnings(cache, finnhub_key)
    prior_consensus = snapshot_consensus_before_release(cache, calendar, scan_time.date())
    discovered_results = record_first_observation(
        cache, calendar, domestic, scan_time
    )
    for event in discovered_results:
        message = (
            f"🕒 BOTIJA | RESULTADOS DETETADOS\n"
            f"Empresa: {event['ticker']} | Dia: {event['date']}\n"
            f"Primeira observação na API Finnhub (UTC): "
            f"{event['first_seen_utc']}\n"
            "Isto NÃO prova a hora de publicação do comunicado. "
            "Confirmar EPS, receitas e previsões futuras na fonte oficial.\n"
            "Nenhuma decisão de LONG/SHORT é garantida.\n"
            "Bloomberg (leitura manual): https://www.bloomberg.com/markets/stocks\n"
            "Dados automáticos: Finnhub. NÃO há ligação à API Bloomberg."
        )
        key = f"actual-observado:{event['ticker']}:{event['date']}"
        if paper is None:
            notify_once(cache, key, message)
        else:
            paper.queue(key, message)
    try:
        official = monitor_companies(
            matching, cache, finnhub_key,
            lambda key, message: paper.queue(key, message)
            if paper is not None else notify_once(cache, key, message)
        )
        LOG.info("Fontes oficiais: %s", official)
    except (RuntimeError, ValueError, OSError) as exc:
        LOG.warning("Análise oficial indisponível nesta ronda: %s", exc)
    catalog = research_rows(matching, cache)
    if catalog:
        write_csv("fontes_empresas.csv", list(catalog[0].keys()), catalog)
    sec_active = bool(os.getenv("SEC_USER_AGENT", "").strip())
    source_registry = build_source_registry(matching, cache, calendar, sec_active)
    catalog_status = source_coverage(source_registry)
    if source_registry:
        write_csv("catalogo_fontes_empresas.csv",
                  list(source_registry[0].keys()), source_registry)
    today = scan_time.date()
    involved = sorted({
        m["earnings_symbol"] for m in matching if m.get("earnings_symbol")
        and relevant_dates(calendar.get(m["earnings_symbol"], []), today)
        != (None, None)
    })
    opinions = {}
    for ticker in involved:
        opinions[ticker] = analysts(cache, finnhub_key, ticker)
        time.sleep(1.25)
    guidance_records = load_guidance_file(ROOT / "guidance_verificado.json")
    rows = []
    min_volume = setting("MIN_VOLUME_24H", 1_000_000, 0, 1_000_000_000)
    max_spread = setting("MAX_SPREAD_PCT", .3, .01, 2)
    for m in sorted(matching, key=lambda x: x["volume24"], reverse=True):
        reporting_symbol = m.get("earnings_symbol") or ""
        recent, next_report = relevant_dates(
            calendar.get(reporting_symbol, []), today
        )
        compared_report = report_with_prior_consensus(
            recent, reporting_symbol, prior_consensus)
        label, score, eps_pct, rev_pct, explanation = assess(
            m, compared_report, opinions.get(reporting_symbol), min_volume)
        if recent and compared_report is None:
            label = "SEM_ESTIMATIVA_ANTERIOR"
        if not reporting_symbol:
            label = "IDENTIDADE_FINANCEIRA_NAO_VALIDADA"
        elif not m.get("paper_eligible") and label in ("OBSERVAR_LONG", "OBSERVAR_SHORT"):
            label = "CONTRATO_PENDENTE_VALIDACAO"
        report_day = recent["date"] if recent else ""
        guidance = guidance_for_event(guidance_records, reporting_symbol, report_day) if report_day else {
            "status": "SEM_RELATORIO", "surprise_pct": None
        }
        seen_row = cache.get("first_observed_results", {}).get(
            reporting_symbol + ":" + report_day, {}
        )
        seen_utc = seen_row.get("first_seen_utc", "")
        official_evidence = official_info(cache, m["ticker"], report_day, seen_utc) if report_day else {}
        rows.append({
            "observado_utc": scan_time.isoformat(), "mercado": m["coin"],
            "empresa": m["company"], "bolsa": m["listing"],
            "mark_somente_referencia": m["mark"], "volume_24h": m["volume24"],
            "ultimo_relatorio": recent["date"] if recent else "",
            "proximos_resultados": next_report["date"] if next_report else "",
            "surpresa_eps_pct": eps_pct, "surpresa_receitas_pct": rev_pct,
            "score_exploratorio": score, "estado": label,
            "classe_ativo": m.get("asset_class"),
            "simbolo_financeiro": reporting_symbol,
            "id_confirmada_por": m.get("identity_basis"),
            "modo_paper_permitido": bool(m.get("paper_eligible")),
            "resultado_paper": "",
            "fonte_estimativas_automaticas": "Finnhub",
            "fonte_preferida_para_conferencia": "Bloomberg.com (manual)",
            "bloomberg_api_conectada": False,
            "guidance_estado": guidance["status"],
            "guidance_surpresa_pct": guidance.get("surprise_pct"),
            "guidance_periodo": guidance.get("period", ""),
            "guidance_fonte": guidance.get("source_url", ""),
            "primeira_deteccao_finnhub_utc": seen_utc,
            "fonte_comunicado_oficial": official_evidence.get("source", "NAO_CONFIRMADA"),
            "url_comunicado": official_evidence.get("url", ""),
            "publicacao_declarada_pela_fonte_utc": official_evidence.get("source_time", ""),
            "atraso_deteccao_minutos": official_evidence.get("delay_minutes"),
        })
        event_for_audit = recent or next_report
        def audit(status):
            rows[-1]["resultado_paper"] = status
            if paper is not None and event_for_audit:
                paper.record_opportunity(
                    m["coin"], m["ticker"], m["company"], event_for_audit["date"],
                    status, eps_pct, rev_pct,
                )
        if next_report:
            key = f"resultados:{m['coin']}:{next_report['date']}"
            notify_once(cache, key,
                f"📅 BOTIJA | Resultados próximos\n{m['company']} ({m['ticker']})\n"
                f"Contrato: {m['coin']}\nData prevista: {next_report['date']}\n"
                + scheduled_label(next_report, m["listing"]) + "\n"
                "Confirmar hora exata no site da empresa. Não indica direção de preço.\n"
                + telegram_links(m["ticker"], m["listing"], cache))
        if label not in ("OBSERVAR_LONG", "OBSERVAR_SHORT"):
            audit("AGENDADO" if not recent and next_report else label)
            continue
        try:
            book = l2book(m["coin"], max_spread)
        except RuntimeError as exc:
            LOG.warning("%s: livro não disponível (%s)", m["coin"], exc)
            audit("LIVRO_API_INDISPONIVEL")
            continue
        if book is None:
            audit("LIVRO_ANTIGO_OU_SEM_LIQUIDEZ")
            continue
        direction = "LONG" if label == "OBSERVAR_LONG" else "SHORT"
        entry = book["ask"] if direction == "LONG" else book["bid"]
        risk = risk_example(
            entry, direction, setting("PAPER_BALANCE_USDC", 1000, 10, 1_000_000),
            setting("LEVERAGE_EXAMPLE", 1, 1, 3),
            setting("RISK_PCT", .5, .1, 1),
            setting("STOP_PCT", 3, .5, 5),
            setting("TAKE_PCT", 3, 1, 15),
            setting("MAX_MARGIN_PCT", 10, 1, 20),
        )
        alert = (
            f"🔎 BOTIJA | HIP-3 | HIPÓTESE DE ESTUDO {direction}\n"
            f"Empresa: {m['company']} ({m['ticker']})\nContrato: {m['coin']}\n"
            f"Relatório: {recent['date']}\n"
            f"Primeiro resultado visto via Finnhub: {seen_utc or 'não apurado'} UTC\n"
            f"Comunicado: {official_evidence.get('source', 'NAO_CONFIRMADA')}\n"
            f"Hora declarada pela fonte: {official_evidence.get('source_time') or 'não apurada'}\n"
            f"Atraso entre fonte e Finnhub: "
            f"{str(official_evidence.get('delay_minutes')) + ' min' if official_evidence.get('delay_minutes') is not None else 'não medido'}\n"
            f"Link oficial: {official_evidence.get('url') or 'não localizado'}\n"
            f"Pontuação (EPS + receitas): {score}, analistas: {explanation}\n"
            f"Surpresa EPS: {eps_pct if eps_pct is not None else 'sem dados'}%\n"
            f"Surpresa receitas: {rev_pct if rev_pct is not None else 'sem dados'}%\n"
            f"Guidance: {guidance['status']}\n"
            f"Surpresa guidance: "
            f"{str(guidance.get('surprise_pct')) + '%' if guidance.get('surprise_pct') is not None else 'não calculável'}\n"
            f"Período guidance: {guidance.get('period', 'não apurado')}\n"
            f"Fonte guidance: {guidance.get('source_url', 'não disponível')}\n"
            f"Estimativas EPS/receitas guardadas: {compared_report['consensus_captured_at']}\n"
            "Dados provisórios: Finnhub; confirmar EPS, receitas e guidance no comunicado original.\n"
            f"Bid {book['bid']:.6g} | Ask {book['ask']:.6g} | Spread {book['spread']:.3f}%\n"
            f"Livro observado em UTC: {book['at']}\n"
            f"Exemplo TEÓRICO: entrada {entry:.6g}, SL {risk['stop']:.6g}, TP {risk['take']:.6g}\n"
            f"Margem {risk['margin']:.2f} USDC, nocional {risk['notional']:.2f} USDC\n"
            f"Perda no SL {risk['loss']:.2f} USDC; ganho bruto no TP {risk['gain']:.2f} USDC\n"
            "SEM ORDEM REAL. Preço pode mudar; não inclui funding, taxas ou derrapagem. "
            "Um ticker coincidente NÃO garante equivalência do contrato à ação.\n"
            + telegram_links(m["ticker"], m["listing"], cache)
        )
        LOG.info("Hipótese de estudo: %s, pontuação %s, %s", m["coin"], score, direction)
        if paper is None:
            notify_once(cache, f"sinal:{m['coin']}:{recent['date']}:{label}", alert)
            audit("ALERTA_SEM_CARTEIRA")
        else:
            if os.getenv("PAPER_REQUIRE_GUIDANCE", "0") == "1" and guidance.get("surprise_pct") is None:
                audit("GUIDANCE_EM_FALTA_PAPER_BLOQUEADA")
                continue
            if (guidance.get("surprise_pct") is not None
                    and guidance.get("direction") in ("POSITIVO", "NEGATIVO")
                    and guidance["direction"] != ("POSITIVO" if direction == "LONG" else "NEGATIVO")):
                audit("GUIDANCE_CONTRADITORIO_PAPER_BLOQUEADA")
                continue
            if os.getenv("PAPER_REQUIRE_OFFICIAL", "0") == "1" and not official_evidence.get("source_time"):
                audit("COMUNICADO_OFICIAL_NAO_LOCALIZADO")
                continue
            seen_at = parse_stamp(seen_utc)
            if (os.getenv("PAPER_REQUIRE_RECENT_DETECTION", "1") == "1"
                    and (not seen_at
                         or not 0 <= (scan_time - seen_at).total_seconds() <=
                         setting("PAPER_MAX_DETECTION_AGE_MIN", 10, 1, 180) * 60)):
                audit("DETECCAO_FORA_DOS_10_MINUTOS")
                continue
            if (today - date.fromisoformat(recent["date"])).days > int(
                    setting("PAPER_MAX_REPORT_AGE_DAYS", 2, 0, 7)):
                LOG.info("Sem posição: relatório %s antigo para %s",
                         recent["date"], m["coin"])
                audit("RESULTADO_JA_ANTIGO")
                continue
            opened_id, reason = paper.try_open(
                m["coin"], m["ticker"], m["company"], recent["date"], direction, book
            )
            if opened_id:
                audit("PAPER_ABERTA")
                LOG.info("Abertura virtual #%s em %s, %s", opened_id, m["coin"], direction)
                paper.queue(
                    f"analise:{opened_id}",
                    alert + "\n\n"
                    f"Posição fictícia #{opened_id}; os três indicadores só "
                    "estão completos quando há guidance estruturado. "
                    "Atrasos de fonte são medidos, não presumidos."
                )
                paper.queue(
                    f"refs:{opened_id}",
                    f"🔗 BOTIJA | FONTES PARA CONFERIR #{opened_id}\n"
                    + telegram_links(m["ticker"], m["listing"], cache)
                    + "\nAs páginas externas são referências do título da empresa; "
                    "o preço da posição virtual vem exclusivamente do livro HIP-3."
                )
            else:
                audit("RECUSADA_" + str(reason).upper())
                LOG.info("Sem posição virtual em %s: %s", m["coin"], reason)
    fields = [
        "observado_utc", "mercado", "empresa", "bolsa",
        "mark_somente_referencia", "volume_24h", "ultimo_relatorio",
        "proximos_resultados", "surpresa_eps_pct", "surpresa_receitas_pct",
        "score_exploratorio", "estado", "classe_ativo", "simbolo_financeiro",
        "id_confirmada_por", "modo_paper_permitido", "resultado_paper",
        "fonte_estimativas_automaticas", "fonte_preferida_para_conferencia",
        "bloomberg_api_conectada",
        "guidance_estado", "guidance_surpresa_pct", "guidance_periodo", "guidance_fonte",
        "primeira_deteccao_finnhub_utc", "fonte_comunicado_oficial",
        "url_comunicado", "publicacao_declarada_pela_fonte_utc", "atraso_deteccao_minutos",
    ]
    write_csv("alertas.csv", fields, rows)
    statuses = {}
    for row in rows:
        key = str(row["estado"])
        statuses[key] = statuses.get(key, 0) + 1
    reporting_symbols = {
        m.get("earnings_symbol") for m in matching if m.get("earnings_symbol")
    }
    events_today = set()
    events_in_7d = set()
    for symbol in reporting_symbols:
        for report in calendar.get(symbol, []):
            try:
                dt = date.fromisoformat(report["date"])
            except (ValueError, KeyError, TypeError):
                continue
            if dt == today:
                events_today.add((symbol, report["date"]))
            if 0 <= (dt - today).days <= 7:
                events_in_7d.add((symbol, report["date"]))
    diagnostic = {
        "scan_utc": scan_time.isoformat(), **coverage,
        "catalogo_fontes": catalog_status,
        "foreign_validation": foreign_validation,
        "dexes_failed": failed,
        "finnhub_calendar_coverage": cache.get("earnings", {}).get("coverage", "indisponivel"),
        "finnhub_calendar_last_update": cache.get("earnings", {}).get("at", ""),
        "earnings_today": len(events_today),
        "earnings_next_7d": len(events_in_7d),
        "known_financial_symbols": len(reporting_symbols),
        "automated_estimates_provider": "Finnhub",
        "manual_research_provider": "Bloomberg.com",
        "bloomberg_api_connected": False,
        "tracked_us_earnings_symbols": len(domestic),
        "us_earnings_window_active": watch_window(calendar, domestic, scan_time),
        "first_observed_results_count": len(cache.get("first_observed_results", {})),
        "official_earnings_evidence_count": len(cache.get("official_earnings_evidence", {})),
        "guidance_structured_events": len(guidance_records),
        "paper_requires_recent_detection": os.getenv("PAPER_REQUIRE_RECENT_DETECTION", "1") == "1",
        "signal_statuses": statuses,
    }
    dest = ROOT / "estado_botija.json"
    temp = ROOT / "estado_botija.tmp"
    temp.write_text(json.dumps(diagnostic, indent=2, ensure_ascii=False),
                    encoding="utf-8")
    temp.replace(dest)
    LOG.info(
        "HIP-3: %d contratos; %d empresas únicas; %d internacionais; "
        "%d sem identificar; %d resultados hoje; %d DEX indisponíveis",
        coverage["hip3_contracts"],
        coverage["unique_companies_by_ticker"],
        coverage["international_tickers"],
        coverage["unknown_contracts"],
        len(events_today), len(failed),
    )
    if os.getenv("SEND_DAILY_SUMMARY", "1") == "1":
        summary = (
            f"📊 BOTIJA | {today.isoformat()}\n"
            f"Contratos HIP-3 identificados: {coverage['hip3_contracts']}\n"
            f"Contratos associados a ações: {coverage['stock_contracts']}\n"
            f"Empresas distintas (símbolo): {coverage['unique_companies_by_ticker']}\n"
            f"Internacionais identificadas: {coverage['international_tickers']}\n"
            f"Internacionais com ticker Finnhub validado: {foreign_validation['foreign_validated']}\n"
            f"Contratos ainda por classificar: {coverage['unknown_contracts']}\n"
            f"DEX indisponíveis: {len(failed)}\n"
            f"Resultados de empresas monitorizadas hoje: {len(events_today)}\n"
            f"Resultados previstos próximos 7 dias: {len(events_in_7d)}\n"
            f"Fonte do calendário: {diagnostic['finnhub_calendar_coverage']}\n"
            "Bloomberg: consulta manual | API não ligada\n"
            "Estimativas automáticas: Finnhub (se disponíveis)\n"
            "Limites: contratos desconhecidos e dados sem estimativa prévia não geram ordens.\n"
        )
        if paper is not None:
            snap = paper.snapshot()
            opportunity_statuses = paper.opportunity_summary(today.isoformat())
            summary += (
                f"Eventos analisados pela primeira vez hoje: "
                f"{sum(opportunity_statuses.values())}\n"
                f"💰 Carteira VIRTUAL\n"
                f"Saldo disponível: {snap['cash']:.2f} USDC\n"
                f"Margem reservada: {snap['reserved_margin']:.2f} USDC\n"
                f"Posições abertas: {snap['open']}\n"
                f"Resultado realizado acumulado: {snap['realized']:+.2f} USDC\n"
                f"Equity estimada: {snap['equity_estimate']:.2f} USDC\n"
                f"Posições sem cotação recente: {snap['stale_positions']}\n"
            )
        summary += "Simulação, sem negociação real; funding excluído."
        if paper is not None:
            paper.queue("resumo:" + today.isoformat(), summary)
        else:
            notify_once(cache, "resumo:" + today.isoformat(), summary)
    cache["sent"] = {key: when for key, when in cache.get("sent", {}).items()
                     if (t := timestamp(when)) and now() - t < timedelta(days=45)}
    save_cache(cache)


def poll_fast_earnings(cache, paper=None):
    """Consulta o calendário rapidamente nas janelas EUA, sem fazer scraping.

    Não confunde o primeiro instante em que a API fornece os números com a
    hora verdadeira do comunicado. Só volta a analisar toda a Hyperliquid
    quando aparece um novo conjunto de resultados de uma empresa seguida.
    """
    api_key = os.getenv("FINNHUB_API_KEY", "").strip()
    if not api_key:
        return False
    current = (cache.get("earnings") or {})
    events = current.get("events") or {}
    tickers = cache.get("us_watch_symbols") or []
    if not watch_window(events, tickers, now()):
        return False
    last_fetch = current.get("at")
    updated = earnings(cache, api_key, force_refresh=True)
    if (cache.get("earnings") or {}).get("at") == last_fetch:
        return False
    found = record_first_observation(cache, updated, tickers, now())
    save_cache(cache)
    if not found:
        return False
    for event in found:
        msg = (
            f"⚡ BOTIJA | RESULTADOS IDENTIFICADOS PELA API\n"
            f"Empresa: {event['ticker']} | Data: {event['date']}\n"
            f"Primeira observação UTC: {event['first_seen_utc']}\n"
            "A fonte de dados é Finnhub; esta não é necessariamente a "
            "hora oficial da publicação. Conferir o comunicado original.\n"
            "Bloomberg (revisão manual): https://www.bloomberg.com/markets/stocks\n"
            "API Bloomberg: não ligada."
        )
        key = f"actual-observado:{event['ticker']}:{event['date']}"
        if paper is None:
            notify_once(cache, key, msg)
        else:
            paper.queue(key, msg)
    LOG.info("Resultados acabados de aparecer na Finnhub: %d", len(found))
    run_cycle(cache, paper)
    return True


def poll_virtual_positions(paper):
    """Segue apenas posições fictícias entre rondas de análise fundamental."""
    if paper is None or not paper.open_positions():
        return
    max_spread = setting("PAPER_MAX_EXIT_SPREAD_PCT", 5, .2, 50)
    def quote_for_position(coin):
        try:
            return l2book(coin, max_spread)
        except RuntimeError as exc:
            LOG.warning("Sem livro recente para %s: %s", coin, exc)
            return None
    paper.update_open_positions(quote_for_position)


def send_outbox(paper):
    if paper is None:
        return
    # A mensagem permanece no SQLite enquanto o envio não tiver sucesso.
    for message in paper.messages(20):
        if not notify(message["content"]):
            break
        paper.mark_sent(message["id"])


def main():
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)s %(message)s")
    loop = os.getenv("MODE", "once").lower() == "loop"
    delay = int(setting("SCAN_INTERVAL_MIN", 15, 5, 1440)) * 60
    poll_seconds = int(setting("PAPER_POLL_SECONDS", 30, 15, 300))
    fast_interval = int(setting("EARNINGS_FAST_POLL_SECONDS", 120, 60, 600))
    paper = None
    if os.getenv("PAPER_ENABLED", "1") == "1":
        initial = setting("PAPER_BALANCE_USDC", 1000, 10, 1_000_000)
        paper = PaperWallet(ROOT / "paper_wallet.sqlite3", initial_cash=initial)
        LOG.info("Carteira virtual carregada; saldo persistido sem reposição automática")
    next_scan = 0.0
    next_watch_check = 0.0
    try:
        while True:
            if time.monotonic() >= next_scan:
                cache = read_cache()
                try:
                    run_cycle(cache, paper)
                except (RuntimeError, OSError, ValueError) as exc:
                    LOG.exception("Ronda sem sucesso; nenhuma ordem real: %s", exc)
                    save_cache(cache)
                finally:
                    next_scan = time.monotonic() + delay
            elif time.monotonic() >= next_watch_check:
                cache = read_cache()
                session_active = watch_window(
                    (cache.get("earnings") or {}).get("events") or {},
                    cache.get("us_watch_symbols") or [], now()
                )
                try:
                    if session_active and poll_fast_earnings(cache, paper):
                        next_scan = time.monotonic() + delay
                except (RuntimeError, OSError, ValueError) as exc:
                    LOG.warning("Verificação rápida de resultados indisponível: %s", exc)
                finally:
                    next_watch_check = time.monotonic() + (
                        fast_interval if session_active else 60
                    )
            if paper is not None:
                try:
                    poll_virtual_positions(paper)
                except (RuntimeError, OSError, ValueError) as exc:
                    LOG.warning("Monitorização de posições virtuais falhou: %s", exc)
            send_outbox(paper)
            if not loop:
                return
            # A cadência curta reduz o risco de não detetar movimentos rápidos,
            # mas não impede gaps nem garante saída com perda máxima de 3%.
            time.sleep(min(poll_seconds, max(1.0, next_scan - time.monotonic())))
    finally:
        if paper is not None:
            paper.close()


if __name__ == "__main__":
    main()
