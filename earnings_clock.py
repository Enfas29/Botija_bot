"""Janelas por empresa para vigiar anúncios de resultados.

As etiquetas BMO/AMC/DMH da Finnhub NÃO são horas de publicação.
Para as ações EUA, usam-se janelas America/New_York com DST. As
empresas internacionais têm fuso não verificado e NÃO entram no relógio
de alta frequência por suposição.
"""
from __future__ import annotations

from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")
LISBON = ZoneInfo("Europe/Lisbon")
WINDOWS = {
    # Minutos indicativos alargados para procurar o comunicado, NÃO horários confirmados.
    "bmo": (time(5, 0), time(9, 30)),
    "amc": (time(16, 0), time(20, 30)),
    "dmh": (time(9, 30), time(16, 0)),
}
LABELS = {
    "bmo": "antes da abertura da bolsa dos EUA",
    "amc": "depois do fecho da bolsa dos EUA",
    "dmh": "durante a sessão regular da bolsa dos EUA",
}


def session_code(report):
    return str(report.get("hour") or "").strip().lower()


def scheduled_label(report, listing):
    """Explica a janela sem fingir saber o minuto exato."""
    kind = session_code(report)
    if kind in WINDOWS:
        if listing not in ("NASDAQ", "OUTRA_USA"):
            return ("Faixa indicada: " + kind.upper()
                    + "; confirmar fuso, bolsa e horário no site da empresa")
        start, end = WINDOWS[kind]
        portuguese_window = ""
        try:
            event_day = date.fromisoformat(str(report.get("date") or ""))
            start_pt = datetime.combine(
                event_day, start, tzinfo=NEW_YORK
            ).astimezone(LISBON)
            end_pt = datetime.combine(
                event_day, end, tzinfo=NEW_YORK
            ).astimezone(LISBON)
            portuguese_window = (
                f" | Portugal: {start_pt.strftime('%d/%m %H:%M')}-"
                f"{end_pt.strftime('%d/%m %H:%M')}"
            )
        except (ValueError, TypeError):
            pass
        return (
            f"Calendário: {LABELS[kind]} ({kind.upper()}). "
            f"Vigilância indicativa {start.strftime('%H:%M')}-"
            f"{end.strftime('%H:%M')} Nova Iorque"
            f"{portuguese_window}; "
            "hora exata da divulgação NÃO confirmada"
        )
    return "Horário ainda não confirmado; consultar relações com investidores"


def watch_window(calendar, us_symbols, moment=None):
    """Vigia só empresas americanas listadas pela Hyperliquid e com dia/hora.

    Nenhum anúncio noutro mercado é excluído do inventário geral; apenas
    evitamos inventar a zona horária de uma cotada internacional.
    """
    when = (moment or datetime.now(timezone.utc)).astimezone(NEW_YORK)
    today = when.date().isoformat()
    local_time = when.time().replace(tzinfo=None)
    for symbol in set(us_symbols or ()):
        for report in calendar.get(symbol, ()):
            if str(report.get("date") or "") != today:
                continue
            bounds = WINDOWS.get(session_code(report))
            if bounds and bounds[0] <= local_time <= bounds[1]:
                return True
    return False


def record_first_observation(cache, calendar, us_symbols, moment=None):
    """Marca a primeira vez que a API MOSTROU os dados, não a hora do PR.

    Não produz sinais por si só. Só regista eventos da data de hoje em
    Nova Iorque e cujos EPS e receitas reais estão ambos presentes.
    """
    when = (moment or datetime.now(timezone.utc)).astimezone(timezone.utc)
    today_ny = when.astimezone(NEW_YORK).date().isoformat()
    seen = cache.setdefault("first_observed_results", {})
    updates = []
    for symbol in set(us_symbols or ()):
        for report in calendar.get(symbol, ()):
            if str(report.get("date") or "") != today_ny:
                continue
            if report.get("eps_actual") is None or report.get("rev_actual") is None:
                continue
            event_key = f"{symbol}:{today_ny}"
            if event_key in seen:
                continue
            data = {
                "ticker": symbol,
                "date": today_ny,
                "first_seen_utc": when.isoformat(),
                "session_type": session_code(report),
                "source": "finnhub_calendar",
                "actual_publication_timestamp_verified": False,
            }
            seen[event_key] = data
            updates.append(data)
    # Não manter indefinidamente informação de eventos antigos.
    if len(seen) > 4000:
        keys = sorted(seen, key=lambda x: seen[x].get("first_seen_utc", ""))
        for key in keys[:-3000]:
            del seen[key]
    return updates
