"""Vigilância de comunicados oficiais: SEC EDGAR e RSS dos sites das empresas.

Sem previsões automáticas de preço a partir de títulos. A SEC exige
User-Agent identificável com contacto válido; não se inventa o contacto.
"""
from __future__ import annotations

import ipaddress
import logging
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo

import requests

from earnings_verification import record_official

LOG = logging.getLogger("botija.fontes")
SEC_TICKERS = "https://www.sec.gov/files/company_tickers.json"
SEC_SUBMISSIONS = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
FINNHUB_PROFILE = "https://finnhub.io/api/v1/stock/profile2"
DOC_FORMS = {"8-K", "10-Q", "10-K", "6-K", "20-F", "40-F", "8-K/A"}
MAX_DOC_BYTES = 3_000_000
session = requests.Session()
session.headers.update({"User-Agent": "Botija-public-research/0.2"})
TODAY = timezone.utc


def now():
    return datetime.now(TODAY)


def parsed_time(value):
    try:
        if not value:
            return None
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=TODAY)
    except (TypeError, ValueError):
        return None


def recent(stamp, hours):
    d = parsed_time(stamp)
    return bool(d and timedelta(seconds=0) <= now() - d < timedelta(hours=hours))


def public_host(url, parent_host=None):
    """Permite só HTTPS e, se existir pai, o domínio empresarial ou subdomínio."""
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower().rstrip(".")
        if parsed.scheme != "https" or not host or "@" in parsed.netloc:
            return False
        if host == "localhost" or host.endswith((".local", ".internal")):
            return False
        try:
            ipaddress.ip_address(host)
            return False
        except ValueError:
            pass
        if "." not in host:
            return False
        if parent_host is None:
            return True
        parent_host = parent_host.lower()
        parent_host = parent_host[4:] if parent_host.startswith("www.") else parent_host
        return host == parent_host or host.endswith("." + parent_host)
    except (ValueError, TypeError):
        return False


def safe_download(url, headers=None, params=None, max_bytes=MAX_DOC_BYTES,
                  parent_host=None):
    if not public_host(url, parent_host):
        raise ValueError("Origem HTTPS não autorizada")
    try:
        with session.get(url, headers=headers, params=params,
                         allow_redirects=False, timeout=(5, 14), stream=True) as resp:
            if not resp.ok:
                raise RuntimeError(f"HTTP {resp.status_code}")
            if int(resp.headers.get("Content-Length", 0)) > max_bytes:
                raise RuntimeError("Documento demasiado grande")
            data = bytearray()
            for chunk in resp.iter_content(16384):
                data.extend(chunk)
                if len(data) > max_bytes:
                    raise RuntimeError("Documento demasiado grande")
            return bytes(data)
    except requests.RequestException as exc:
        raise RuntimeError(f"Falha HTTPS: {type(exc).__name__}") from None


def cache_item(cache, key):
    value = cache.get(key, {})
    return value if isinstance(value, dict) else {}


def sec_ticker_map(cache, user_agent):
    saved = cache_item(cache, "sec_ticker_map")
    if recent(saved.get("at"), 24):
        return saved.get("tickers", {})
    try:
        payload = safe_download(SEC_TICKERS, headers={"User-Agent": user_agent},
                                max_bytes=1_500_000)
        import json
        raw = json.loads(payload)
        if not isinstance(raw, dict):
            raise ValueError("SEC: mapeamento inesperado")
        data = {}
        for item in raw.values():
            if not isinstance(item, dict):
                continue
            ticker = str(item.get("ticker", "")).upper()
            try:
                cik = int(item.get("cik_str", 0))
            except (TypeError, ValueError):
                continue
            if re.fullmatch(r"[A-Z0-9.\-]{1,14}", ticker) and cik > 0:
                data[ticker] = {"cik": cik, "name": item.get("title", "")}
        if not data:
            raise ValueError("SEC sem tickers")
        cache["sec_ticker_map"] = {"at": now().isoformat(), "tickers": data}
        return data
    except (RuntimeError, ValueError) as exc:
        LOG.warning("SEC diretório indisponível: %s", exc)
        return saved.get("tickers", {}) if recent(saved.get("at"), 24*7) else {}


def sec_recent_filings(ticker, mapping, user_agent):
    info = mapping.get(ticker)
    if not info:
        return []
    cik = info["cik"]
    url = SEC_SUBMISSIONS.format(cik=cik)
    try:
        import json
        record = json.loads(safe_download(url, headers={"User-Agent": user_agent}, max_bytes=5_000_000))
        recent_table = record.get("filings", {}).get("recent", {})
        forms = recent_table.get("form", [])
        filings = []
        for i, form in enumerate(forms[:250]):
            if form not in DOC_FORMS:
                continue
            filed = recent_table.get("filingDate", [])
            accession = recent_table.get("accessionNumber", [])
            documents = recent_table.get("primaryDocument", [])
            descriptions = recent_table.get("primaryDocDescription", [])
            items = recent_table.get("items", [])
            accepted = recent_table.get("acceptanceDateTime", [])
            if not all(i < len(array) for array in (filed, accession, documents)):
                continue
            file_date = str(filed[i])
            acc, doc = str(accession[i]), str(documents[i])
            if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", acc) or not re.fullmatch(r"[A-Za-z0-9_.-]+", doc):
                continue
            doc_link = (
                f"https://www.sec.gov/Archives/edgar/data/{cik}/"
                f"{acc.replace('-', '')}/{doc}"
            )
            filings.append({
                "ticker": ticker, "form": form, "date": file_date,
                "accession": acc, "url": doc_link,
                "description": str(descriptions[i]) if i < len(descriptions) else "",
                "items": str(items[i]) if i < len(items) else "",
                "accepted_at": str(accepted[i]) if i < len(accepted) else "",
            })
        return filings
    except (RuntimeError, ValueError, TypeError) as exc:
        LOG.warning("SEC %s indisponível: %s", ticker, exc)
        return []


def kind(form, items):
    if form == "10-K":
        return "Relatório anual auditado"
    if form == "10-Q":
        return "Relatório trimestral"
    if form == "20-F":
        return "Relatório anual emitente estrangeiro"
    if form == "6-K":
        return "Atualização oficial emitente estrangeiro"
    if "2.02" in items:
        return "Resultados financeiros divulgados"
    if "5.02" in items:
        return "Alterações na administração"
    if "1.01" in items:
        return "Contrato relevante divulgado"
    return "Acontecimento empresarial comunicado"


def process_sec(ticker, company, sec_map, user_agent, emit, cache=None):
    filings = sec_recent_filings(ticker, sec_map, user_agent)
    seen = 0
    for filing in filings:
        try:
            d = date.fromisoformat(filing["date"])
        except (ValueError, TypeError):
            continue
        days_old = (now().date() - d).days
        if not 0 <= days_old <= 2:
            continue
        # Publicações da SEC: sempre ligadas ao documento original.
        text = (
            f"🏛️ BOTIJA | DOCUMENTO OFICIAL SEC\n"
            f"{company} ({ticker})\n"
            f"Tipo: {filing['form']} — {kind(filing['form'], filing['items'])}\n"
            f"Data de submissão: {filing['date']}\n"
            f"Fonte oficial: {filing['url']}\n"
            "Informação confirmada pela SEC. Não determina, por si só, a direção do preço."
        )
        emit(f"sec:{filing['accession']}", text)
        if (cache is not None and filing["form"].startswith("8-K")
                and "2.02" in filing["items"]):
            record_official(
                cache, ticker, filing["date"], "sec_8k_202",
                filing["url"], filing.get("accepted_at"),
                title=filing.get("description", ""),
                sec_accession=filing["accession"],
            )
        seen += 1
        if seen >= 3:
            break
    return seen


class FeedFinder(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        href = values.get("href", "")
        if not href:
            return
        if tag == "link" and "alternate" in values.get("rel", "") and any(
                word in values.get("type", "").lower() for word in ("rss", "atom", "xml")):
            self.links.append(href)
        elif tag == "a" and any(word in href.lower() for word in ("rss", "feed.xml", "atom.xml")):
            self.links.append(href)


def company_profile(cache, api_key, ticker):
    saved = cache_item(cache_item(cache, "profiles"), ticker)
    if recent(saved.get("at"), 24 * (7 if saved.get("website") else 1)):
        return saved.get("website")
    if not api_key:
        return None
    try:
        res = session.get(FINNHUB_PROFILE, params={"symbol": ticker, "token": api_key},
                          timeout=(5, 13))
        if not res.ok:
            raise RuntimeError(f"HTTP {res.status_code}")
        data = res.json()
        raw_url = data.get("weburl", "") if isinstance(data, dict) else ""
        website = "https://" + raw_url.split("://", 1)[-1].rstrip("/") if raw_url else ""
        if website and not public_host(website):
            website = ""
        cache.setdefault("profiles", {})[ticker] = {
            "website": website, "at": now().isoformat()
        }
        return website or None
    except (requests.RequestException, ValueError, RuntimeError) as exc:
        LOG.warning("Perfil da empresa %s: %s", ticker, type(exc).__name__)
        cache.setdefault("profiles", {})[ticker] = {
            "website": "", "at": now().isoformat()
        }
        return None


def find_feed(cache, ticker, website):
    website = website.rstrip("/")
    parent = urlsplit(website).hostname
    cached = cache_item(cache_item(cache, "feeds"), ticker)
    if recent(cached.get("at"), 24 * (7 if cached.get("url") else 2)):
        return cached.get("url") or None
    candidates = []
    try:
        source = safe_download(website, parent_host=parent, max_bytes=1_000_000)
        finder = FeedFinder()
        finder.feed(source.decode("utf-8", errors="replace"))
        candidates = [urljoin(website + "/", link) for link in finder.links]
    except (RuntimeError, ValueError):
        pass
    candidates += [
        website + "/rss.xml", website + "/feed",
        website + "/investors/rss", website + "/newsroom/rss.xml",
    ]
    feed_url = None
    for url in dict.fromkeys(candidates):
        if not public_host(url, parent):
            continue
        try:
            doc = safe_download(url, parent_host=parent, max_bytes=1_000_000)
            root = ET.fromstring(doc)
            if root.tag.lower() in ("rss", "feed") or root.tag.lower().endswith("}feed"):
                feed_url = url
                break
        except (RuntimeError, ValueError, ET.ParseError):
            continue
    cache.setdefault("feeds", {})[ticker] = {
        "at": now().isoformat(), "url": feed_url or ""
    }
    return feed_url


def published(raw):
    try:
        dt = parsedate_to_datetime(raw)
        return dt if dt.tzinfo else dt.replace(tzinfo=TODAY)
    except (TypeError, ValueError, IndexError):
        return parsed_time(raw)


def feed_entries(doc, parent_host):
    root = ET.fromstring(doc)
    entries = []
    for node in list(root.findall(".//item")) + list(root.findall("{*}entry")):
        title = (node.findtext("title") or node.findtext("{*}title") or "").strip()
        link = node.findtext("link") or ""
        if not link:
            el = node.find("{*}link")
            link = el.get("href", "") if el is not None else ""
        pub = (node.findtext("pubDate") or node.findtext("{*}published")
               or node.findtext("{*}updated") or "")
        when = published(pub)
        if not title or len(title) > 400 or not when:
            continue
        if not 0 <= (now() - when).total_seconds() <= 60*60*48:
            continue
        if not public_host(link, parent_host):
            continue
        entries.append({"title": title, "link": link,
                        "published": when.isoformat()})
    return entries


def classify_title(title):
    t = title.lower()
    if any(w in t for w in ("earnings", "financial results", "revenue", "quarterly", "guidance", "resultados", "receitas")):
        return "Resultados / perspetivas financeiras"
    if any(w in t for w in ("merger", "acquisition", "partnership", "contract", "fusão", "aquisição", "parceria")):
        return "Estratégia / negócio"
    if any(w in t for w in ("cyber", "breach", "segurança", "incident")):
        return "Possível incidente"
    return "Comunicado empresarial"


def looks_like_published_results(title):
    """Só títulos que sugerem resultados JÁ divulgados; nunca extrai números."""
    t = " ".join(str(title).lower().split())
    if any(w in t for w in (
            "preview", "expected", "to report", "will report", "scheduled",
            "schedule", "upcoming", "date for", "announces date",
            "earnings call", "conference call", "presentation details",
            "prévia", "agenda", "vai divulgar", "divulgará",
            "announcement date", "announce date")):
        return False
    return any(w in t for w in (
        "reports quarterly", "reports third-quarter", "reports fourth-quarter",
        "reports first-quarter", "reports second-quarter",
        "announces quarterly results", "announces financial results",
        "quarterly earnings results", "quarterly financial results",
        "earnings results", "reported earnings", "financial results for",
        "resultados financeiros do", "divulga resultados",
    ))


def process_website(ticker, company, website, cache, emit,
                    evidence_cache=None):
    parent = urlsplit(website).hostname
    feed = find_feed(cache, ticker, website)
    if not feed:
        return 0
    try:
        doc = safe_download(feed, parent_host=parent, max_bytes=1_000_000)
        items = feed_entries(doc, parent)
    except (RuntimeError, ValueError, ET.ParseError) as exc:
        LOG.warning("Feed %s inacessível: %s", ticker, type(exc).__name__)
        return 0
    for item in items[:4]:
        if evidence_cache is not None and looks_like_published_results(item["title"]):
            published_at = parsed_time(item["published"])
            if published_at:
                record_official(
                    evidence_cache, ticker, published_at.astimezone(
                        ZoneInfo("America/New_York")).date().isoformat(),
                    "company_rss", item["link"], item["published"],
                    title=item["title"]
                )
        emit(f"ir:{ticker}:{item['link']}", (
            f"📰 BOTIJA | COMUNICADO NO SITE OFICIAL\n"
            f"{company} ({ticker})\n"
            f"Categoria: {classify_title(item['title'])}\n"
            f"Título: {item['title']}\n"
            f"Publicado: {item['published']}\n"
            f"Fonte: {item['link']}\n"
            "Título encontrado no domínio empresarial. Ler o documento completo antes de negociar; "
            "não é um sinal LONG ou SHORT."
        ))
    return len(items[:4])


def monitor_companies(markets, cache, api_key, emit):
    """Cobre todos os tickers ao longo de rondas; orçamento API rotativo."""
    if os.getenv("OFFICIAL_MONITOR_ENABLED", "1") != "1":
        return {"companies": 0, "sec": 0, "ir": 0}
    names = {m["ticker"]: (m["company"], m.get("earnings_symbol") or "")
             for m in markets if m.get("company")}
    if not names:
        return {"companies": 0, "sec": 0, "ir": 0}
    saved = cache.setdefault("official_sources", {})
    polls = saved.setdefault("polls", {})
    user_agent = os.getenv("SEC_USER_AGENT", "").strip()
    if user_agent and ("@" not in user_agent or len(user_agent) < 14):
        LOG.warning("SEC_USER_AGENT deve conter nome do projeto e email válido")
        user_agent = ""
    if not user_agent:
        LOG.warning("SEC inativo: configurar SEC_USER_AGENT com email de contacto real")
    sec_map = sec_ticker_map(saved, user_agent) if user_agent else {}
    try:
        max_companies = int(os.getenv("OFFICIAL_PER_CYCLE", "12"))
    except ValueError:
        max_companies = 12
    max_companies = max(1, min(20, max_companies))
    due = []
    for ticker, (company, reporting_symbol) in names.items():
        poll = cache_item(polls, ticker)
        do_sec = bool(sec_map) and not recent(poll.get("sec"), 6)
        do_ir = bool(api_key) and not recent(poll.get("ir"), 12)
        if do_sec or do_ir:
            last = min((parsed_time(poll.get("sec")) or datetime(2000, 1, 1, tzinfo=TODAY)),
                       (parsed_time(poll.get("ir")) or datetime(2000, 1, 1, tzinfo=TODAY)))
            due.append((last, ticker, company, reporting_symbol, do_sec, do_ir))
    checked_sec = checked_ir = 0
    for _, ticker, company, reporting_symbol, do_sec, do_ir in sorted(due)[:max_companies]:
        if do_sec:
            process_sec(ticker, company, sec_map, user_agent, emit, cache)
            polls.setdefault(ticker, {})["sec"] = now().isoformat()
            checked_sec += 1
            time.sleep(.3)
        if do_ir:
            website = company_profile(
                saved, api_key, reporting_symbol or ticker
            )
            if website:
                process_website(ticker, company, website, saved, emit, cache)
            polls.setdefault(ticker, {})["ir"] = now().isoformat()
            checked_ir += 1
            time.sleep(.6)
    return {"companies": len(names), "sec": checked_sec, "ir": checked_ir}
