"""Auditoria de resultados: comunicados oficiais, estimativas e guidance.

O guidance NÃO é extraído automaticamente dos títulos das notícias nem da
Finnhub earningsCalendar: o endpoint não disponibiliza esse campo.
É aceite apenas entrada estruturada em /data/guidance_verificado.json, com
fonte HTTPS oficial e consenso congelado ANTES do dia da divulgação.

A hora de publicação constante num RSS ou 8-K é declarada pela fonte;
pode diferir da divulgação inicial dos resultados.
"""
from __future__ import annotations

import json
import math
import re
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

UTC = timezone.utc
SYMBOL = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,19}$")
RELEASE_WINDOW_SECONDS = 12 * 3600


def parse_stamp(raw):
    try:
        if not raw:
            return None
        value = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return value.astimezone(UTC) if value.tzinfo else None
    except (TypeError, ValueError, OverflowError):
        return None


def official_https(value):
    """Recusa links de texto, locais e sem HTTPS; domínio empresarial é conferido fora."""
    try:
        url = urlsplit(str(value))
        host = (url.hostname or "").lower()
        return (
            url.scheme == "https" and bool(host) and "." in host
            and not host.endswith((".local", ".internal"))
            and host != "localhost" and url.username is None
            and url.password is None
            and len(str(value)) <= 1000
        )
    except (TypeError, ValueError):
        return False


def record_official(cache, ticker, announcement_date, source, link, published_at,
                    discovered_at=None, title="", sec_accession=""):
    """Primeiro comunicado da data, sem equiparar divulgação SEC a primeira notícia."""
    if not SYMBOL.fullmatch(str(ticker)) or source not in ("company_rss", "sec_8k_202"):
        return None
    try:
        date.fromisoformat(str(announcement_date))
    except (TypeError, ValueError):
        return None
    if not official_https(link):
        return None
    when = parse_stamp(published_at)
    discovered = parse_stamp(discovered_at) if discovered_at else datetime.now(UTC)
    if not when or not discovered:
        return None
    delta = (discovered - when).total_seconds()
    if not -300 <= delta <= 48 * 3600:
        return None
    evidence = {
        "ticker": str(ticker), "date": str(announcement_date),
        "source": source, "source_url": str(link),
        "source_published_at_utc": when.isoformat(),
        "first_detected_utc": discovered.isoformat(),
        "observed_delay_seconds": max(0, round(delta)),
        "published_time_is_source_claim": True,
        "true_first_company_release_confirmed": False,
        "headline": str(title)[:300],
        "sec_accession": str(sec_accession)[:40],
    }
    key = f"{ticker}:{announcement_date}"
    store = cache.setdefault("official_earnings_evidence", {})
    original = store.get(key)
    if not original or parse_stamp(evidence["first_detected_utc"]) < parse_stamp(
            original.get("first_detected_utc")):
        store[key] = evidence
    return store[key]


def official_info(cache, symbol, day, first_seen=None):
    value = cache.get("official_earnings_evidence", {}).get(f"{symbol}:{day}")
    found = parse_stamp(first_seen)
    if not isinstance(value, dict):
        return {"source": "NAO_CONFIRMADA", "url": "", "source_time": "",
                "first_seen_utc": first_seen or "", "delay_minutes": None}
    published = parse_stamp(value.get("source_published_at_utc"))
    lag = None
    if found and published:
        seconds = (found - published).total_seconds()
        if 0 <= seconds <= 48 * 3600:
            lag = round(seconds / 60, 2)
    return {
        "source": value.get("source", "NAO_CONFIRMADA"),
        "url": value.get("source_url", ""),
        "source_time": value.get("source_published_at_utc", ""),
        "first_seen_utc": first_seen or "",
        "delay_minutes": lag,
    }


def _amount(value):
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError, OverflowError):
        return None


def guidance_surprise(entry, report_day):
    """Compara mesma métrica/período/unidade; verifica snapshot pré-anúncio."""
    if not isinstance(entry, dict):
        return {"status": "SEM_GUIDANCE_VALIDADO", "surprise_pct": None}
    required = ("metric", "period", "unit", "consensus", "actual",
                "consensus_captured_at", "source_url", "source_published_at")
    if any(entry.get(k) in (None, "") for k in required):
        return {"status": "GUIDANCE_INCOMPLETO", "surprise_pct": None}
    if not official_https(entry["source_url"]):
        return {"status": "GUIDANCE_FONTE_INVALIDA", "surprise_pct": None}
    cstamp = parse_stamp(entry["consensus_captured_at"])
    published = parse_stamp(entry["source_published_at"])
    try:
        day = date.fromisoformat(report_day)
    except ValueError:
        return {"status": "DATA_INVALIDA", "surprise_pct": None}
    if not cstamp or not published or cstamp.date() >= day:
        return {"status": "SEM_CONSENSO_PREVIO", "surprise_pct": None}
    if published.date() < day:
        return {"status": "PUBLICACAO_INCONSISTENTE", "surprise_pct": None}
    metric = str(entry["metric"]).strip().lower()
    period = str(entry["period"]).strip().upper()
    unit = str(entry["unit"]).strip().upper()
    if metric not in ("revenue", "eps") or not re.fullmatch(r"[A-Z0-9\-]{2,20}", period):
        return {"status": "METRICA_OU_PERIODO_INVALIDO", "surprise_pct": None}
    if unit not in ("USD", "EUR", "USD_MILLIONS", "EUR_MILLIONS", "USD_BILLIONS"):
        return {"status": "UNIDADE_INVALIDA", "surprise_pct": None}
    actual = _amount(entry["actual"])
    estimate = _amount(entry["consensus"])
    if actual is None or estimate is None or abs(estimate) < 1e-10:
        return {"status": "VALORES_INVALIDOS", "surprise_pct": None}
    diff = (actual - estimate) / abs(estimate) * 100
    direction = "POSITIVO" if diff > 1 else "NEGATIVO" if diff < -1 else "NEUTRO"
    return {
        "status": "VALIDADO_POR_DADOS_E_FONTE_DECLARADA",
        "surprise_pct": round(diff, 4), "direction": direction,
        "metric": metric, "period": period, "unit": unit,
        "consensus": estimate, "actual": actual, "source_url": entry["source_url"],
        "source_time": published.isoformat(),
        "consensus_captured_at": cstamp.isoformat(),
        "validation_scope": "validação estrutural; valores requerem conferência humana",
    }


def load_guidance_file(path):
    """O ficheiro é fornecido localmente pelo operador, nunca é inventado.

    Formato {"AMD:2026-11-03": {"metric":"revenue", "period":"2026-Q4",
      "unit":"USD_BILLIONS", "consensus":..., "actual":...,
      "consensus_captured_at":"...", "source_url":"https://...",
      "source_published_at":"..."}}.
    """
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return {}
        return {k: v for k, v in raw.items()
                if isinstance(k, str) and len(k) <= 42 and isinstance(v, dict)}
    except (OSError, ValueError, TypeError):
        return {}


def guidance_for_event(records, ticker, day):
    return guidance_surprise(records.get(f"{ticker}:{day}"), day)
