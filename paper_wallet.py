"""Carteira virtual Botija: USDC fictício, SQLite, sem execução de ordens.

Taxas e derrapagem aproximadas, funding omitido. Nunca comunica com uma
exchange para negociar e não utiliza chaves privadas.
"""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def utcnow():
    return datetime.now(timezone.utc)


def positive_env(name, default, low, high):
    try:
        n = float(os.getenv(name, str(default)))
        return min(high, max(low, n))
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _direction_sign(direction):
    if direction == "LONG":
        return 1
    if direction == "SHORT":
        return -1
    raise ValueError("Direção desconhecida")


def exit_price_for_margin_roi(entry_px, direction, target_pct, leverage, fee_pct):
    """Preço-alvo para retorno líquido aproximado sobre a margem usada.

    Considera comissão à entrada e saída, com execução ao preço calculado.
    Não garante execução nem limita a perda em gaps/baixa liquidez.
    """
    sign = _direction_sign(direction)
    fee_ratio = fee_pct / 100
    target_on_notional = (target_pct / 100) / leverage
    denominator = sign - fee_ratio
    if entry_px <= 0 or leverage <= 0 or denominator == 0:
        raise ValueError("Parâmetros inválidos")
    result = entry_px * (sign + fee_ratio + target_on_notional) / denominator
    if result <= 0:
        raise ValueError("Preço-alvo não é positivo")
    return result


class PaperWallet:
    def __init__(self, path, initial_cash=1000):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=20)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA busy_timeout=20000")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS paper_account (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            cash REAL NOT NULL, initial_cash REAL NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS paper_positions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            signal_key TEXT NOT NULL UNIQUE,
            coin TEXT NOT NULL, ticker TEXT NOT NULL,
            direction TEXT NOT NULL CHECK (direction IN ('LONG', 'SHORT')),
            company TEXT NOT NULL, report_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'OPEN',
            opened_at TEXT NOT NULL,
            entry_px REAL NOT NULL, quantity REAL NOT NULL,
            margin REAL NOT NULL, notional REAL NOT NULL,
            entry_fee REAL NOT NULL, stop_px REAL NOT NULL, take_px REAL NOT NULL,
            last_exit_px REAL, last_mark_at TEXT,
            closed_at TEXT, exit_px REAL, exit_fee REAL,
            pnl_net REAL, close_reason TEXT
        );
        CREATE INDEX IF NOT EXISTS paper_positions_open_idx ON paper_positions(status);
        CREATE TABLE IF NOT EXISTS paper_opportunities (
            coin TEXT NOT NULL, ticker TEXT NOT NULL,
            company TEXT NOT NULL, event_date TEXT NOT NULL,
            first_seen_at TEXT NOT NULL, last_seen_at TEXT NOT NULL,
            status TEXT NOT NULL, eps_surprise_pct REAL,
            revenue_surprise_pct REAL,
            PRIMARY KEY (coin, event_date)
        );
        CREATE TABLE IF NOT EXISTS paper_outbox (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key TEXT NOT NULL UNIQUE, content TEXT NOT NULL,
            created_at TEXT NOT NULL, sent_at TEXT
        );
        """)
        if not self.db.execute("SELECT id FROM paper_account WHERE id=1").fetchone():
            with self.db:
                self.db.execute(
                    "INSERT INTO paper_account VALUES (1, ?, ?, ?)",
                    (float(initial_cash), float(initial_cash), utcnow().isoformat()),
                )

    def close(self):
        self.db.close()

    def queue(self, key, content):
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO paper_outbox (key,content,created_at) VALUES (?,?,?)",
                (key, content, utcnow().isoformat()),
            )

    def messages(self, limit=15):
        return self.db.execute(
            "SELECT id,content FROM paper_outbox WHERE sent_at IS NULL ORDER BY id LIMIT ?",
            (int(limit),),
        ).fetchall()

    def mark_sent(self, message_id):
        with self.db:
            self.db.execute(
                "UPDATE paper_outbox SET sent_at=? WHERE id=? AND sent_at IS NULL",
                (utcnow().isoformat(), message_id),
            )

    def open_positions(self):
        return self.db.execute(
            "SELECT * FROM paper_positions WHERE status='OPEN' ORDER BY opened_at"
        ).fetchall()

    def snapshot(self):
        account = self.db.execute("SELECT * FROM paper_account WHERE id=1").fetchone()
        positions = self.open_positions()
        realized_row = self.db.execute(
            "SELECT COALESCE(SUM(pnl_net),0) AS p FROM paper_positions WHERE status='CLOSED'"
        ).fetchone()
        unreal = 0.0
        stale = 0
        for p in positions:
            if p["last_exit_px"] is None or not p["last_mark_at"]:
                stale += 1
                continue
            try:
                stamp = datetime.fromisoformat(p["last_mark_at"])
                if (utcnow() - stamp).total_seconds() > 900:
                    stale += 1
                    continue
            except ValueError:
                stale += 1
                continue
            gross = _direction_sign(p["direction"]) * (
                p["last_exit_px"] - p["entry_px"]
            ) * p["quantity"]
            unreal += max(-p["margin"], gross - p["last_exit_px"] *
                          p["quantity"] * positive_env("PAPER_FEE_PCT", .05, 0, .3) / 100)
        margins = sum(p["margin"] for p in positions)
        return {
            "cash": account["cash"],
            "initial": account["initial_cash"],
            "open": len(positions),
            "reserved_margin": margins,
            "equity_estimate": account["cash"] + margins + unreal,
            "unrealized_estimate": unreal,
            "stale_positions": stale,
            "realized": realized_row["p"],
        }

    def try_open(self, coin, ticker, company, report_date, direction, quote):
        """Compra/vende apenas em papel, usando o lado executável do livro."""
        sign = _direction_sign(direction)
        if not isinstance(quote, dict):
            return None, "sem_preco"
        bid = float(quote.get("bid", 0))
        ask = float(quote.get("ask", 0))
        if not 0 < bid <= ask:
            return None, "spread_invalido"
        key = f"{coin}:{report_date}:{direction}"
        if self.db.execute(
            "SELECT id FROM paper_positions WHERE signal_key=?", (key,)
        ).fetchone():
            return None, "ja_experimentado"
        # A mesma apresentação de resultados não deve originar várias
        # entradas fictícias só porque a empresa aparece em várias DEX.
        if self.db.execute(
            "SELECT id FROM paper_positions WHERE ticker=? AND report_date=?",
            (ticker, report_date)
        ).fetchone():
            return None, "evento_ja_experimentado"
        if self.db.execute(
            "SELECT id FROM paper_positions WHERE ticker=? AND status='OPEN'",
            (ticker,)
        ).fetchone():
            return None, "empresa_ja_em_posicao"
        if self.db.execute(
            "SELECT id FROM paper_positions WHERE coin=? AND status='OPEN'", (coin,)
        ).fetchone():
            return None, "posicao_existente"
        snap = self.snapshot()
        max_open = int(positive_env("PAPER_MAX_OPEN", 4, 1, 15))
        if snap["open"] >= max_open:
            return None, "limite_posicoes"
        cash = snap["cash"]
        initial = snap["initial"]
        equity = max(0, snap["equity_estimate"])
        reserve = initial * positive_env("PAPER_RESERVE_PCT", 30, 0, 80) / 100
        available = max(0, cash - reserve)
        leverage = positive_env("LEVERAGE_EXAMPLE", 1, 1, 3)
        stop_pct = positive_env("STOP_PCT", 3, .5, 6)
        take_pct = positive_env("TAKE_PCT", 3, 1, 20)
        fee_pct = positive_env("PAPER_FEE_PCT", .05, 0, .3)
        slippage_pct = positive_env("PAPER_SLIPPAGE_PCT", .05, 0, .5)
        entry = (ask if sign == 1 else bid) * (1 + sign * slippage_pct / 100)
        fee_ratio = fee_pct / 100
        risk_budget = equity * positive_env("RISK_PCT", .5, .1, 1) / 100
        cost_ratio = stop_pct / 100 + 2 * fee_ratio + 2 * slippage_pct / 100
        notional = min(
            risk_budget / cost_ratio,
            equity * positive_env("MAX_MARGIN_PCT", 10, 1, 20) / 100 * leverage,
            available * leverage / (1 + fee_ratio * leverage),
        )
        if notional < 5 or entry <= 0:
            return None, "saldo_insuficiente"
        margin = notional / leverage
        entry_fee = notional * fee_ratio
        if margin + entry_fee > available + 1e-8:
            return None, "reserva_insuficiente"
        stop = exit_price_for_margin_roi(
            entry, direction, -stop_pct, leverage, fee_pct)
        take = exit_price_for_margin_roi(
            entry, direction, take_pct, leverage, fee_pct)
        stamp = utcnow().isoformat()
        with self.db:
            self.db.execute(
                "UPDATE paper_account SET cash=cash-? WHERE id=1",
                (margin + entry_fee,),
            )
            cursor = self.db.execute(
                """INSERT INTO paper_positions
                (signal_key,coin,ticker,direction,company,report_date,status,
                 opened_at,entry_px,quantity,margin,notional,entry_fee,stop_px,take_px)
                VALUES (?,?,?,?,?,?,'OPEN',?,?,?,?,?,?,?,?)""",
                (key, coin, ticker, direction, company, report_date, stamp,
                 entry, notional / entry, margin, notional, entry_fee, stop, take),
            )
            position_id = cursor.lastrowid
            self.db.execute(
                "INSERT OR IGNORE INTO paper_outbox (key,content,created_at) VALUES (?,?,?)",
                (f"open:{position_id}", (
                    f"🟠 BOTIJA | ENTRADA VIRTUAL #{position_id}\n"
                    f"{company} ({ticker}) | {coin}\n"
                    f"Direção: {direction} | Relatório: {report_date}\n"
                    f"Entrada simulada: {entry:.6g}\n"
                    f"Valor nocional: {notional:.2f} USDC | Margem: {margin:.2f} USDC\n"
                    f"Stop teórico: {stop:.6g} | Take teórico: {take:.6g}\n"
                    f"Objetivos de retorno líquido sobre a margem: -{stop_pct:g}% / +{take_pct:g}%\n"
                    f"Taxa entrada estimada: {entry_fee:.3f} USDC\n"
                    f"Saldo disponível: {cash-margin-entry_fee:.2f} USDC\n"
                    "SIMULAÇÃO sem ordem real. Stop não garante perda máxima; "
                    "pode exceder o alvo com gaps, deslizamento, comissões e funding."
                ), stamp),
            )
        return position_id, "aberta"

    def record_opportunity(self, coin, ticker, company, event_date, status,
                           eps_surprise=None, revenue_surprise=None):
        """Audita oportunidades, incluindo rejeições. Uma linha/evento/DEX."""
        if not event_date:
            return False
        stamp = utcnow().isoformat()
        with self.db:
            self.db.execute(
                """INSERT INTO paper_opportunities
                (coin,ticker,company,event_date,first_seen_at,last_seen_at,
                 status,eps_surprise_pct,revenue_surprise_pct)
                VALUES (?,?,?,?,?,?,?,?,?)
                ON CONFLICT(coin,event_date) DO UPDATE SET
                    last_seen_at=excluded.last_seen_at,
                    status=excluded.status,
                    eps_surprise_pct=excluded.eps_surprise_pct,
                    revenue_surprise_pct=excluded.revenue_surprise_pct
                """,
                (coin, ticker, company, event_date, stamp, stamp,
                 status, eps_surprise, revenue_surprise),
            )
        return True

    def opportunity_summary(self, calendar_day=None):
        """Resumo da auditoria; contagem de eventos identificados por dia."""
        day = calendar_day or utcnow().date().isoformat()
        results = self.db.execute(
            """SELECT status, COUNT(*) AS n FROM paper_opportunities
               WHERE substr(first_seen_at,1,10)=?
               GROUP BY status""", (day,),
        ).fetchall()
        return {r["status"]: int(r["n"]) for r in results}

    def queue_ten_trade_report(self):
        """Envia um balanço por cada 10 fechos simulados, uma única vez.

        A ordem dos fechos é persistida em SQLite. Não mistura retornos
        percentuais com a evolução do saldo da conta.
        """
        rows = self.db.execute(
            "SELECT id, pnl_net, entry_fee, exit_fee FROM paper_positions "
            "WHERE status='CLOSED' ORDER BY closed_at, id"
        ).fetchall()
        total = len(rows)
        if total < 10 or total % 10 != 0:
            return False
        group = rows[-10:]
        profits = [float(p["pnl_net"]) for p in group]
        wins = sum(p > 0.0000001 for p in profits)
        losses = sum(p < -0.0000001 for p in profits)
        even = 10 - wins - losses
        pnl = sum(profits)
        total_fees = sum(
            float(p["entry_fee"]) + float(p["exit_fee"] or 0) for p in group
        )
        snapshot = self.snapshot()
        group_num = total // 10
        text = (
            f"📊 BOTIJA | BALANÇO DE 10 OPERAÇÕES VIRTUAIS (Lote {group_num})\n"
            f"Fechos contabilizados: {total - 9}–{total}\n"
            f"Positivas: {wins} | Negativas: {losses} | Neutras: {even}\n"
            f"Taxa de acerto: {wins * 10:.1f}%\n"
            f"Lucro/prejuízo líquido do lote: {pnl:+.2f} USDC\n"
            f"Resultado médio por posição: {pnl / 10:+.2f} USDC\n"
            f"Taxas estimadas do lote: {total_fees:.2f} USDC\n"
            f"Resultado realizado acumulado: {snapshot['realized']:+.2f} USDC\n"
            f"Saldo disponível: {snapshot['cash']:.2f} USDC\n"
            f"Posições abertas: {snapshot['open']}\n"
            "Todos os valores são fictícios. Funding, execução real e "
            "a profundidade completa de liquidez não estão incluídos."
        )
        self.queue(f"batch:{group_num}", text)
        return True

    def update_open_positions(self, quote_reader):
        """Cotação atualizada por quem chama, que valida a frescura do livro."""
        events = []
        for p in self.open_positions():
            quote = quote_reader(p["coin"])
            if not isinstance(quote, dict):
                continue
            bid, ask = float(quote.get("bid", 0)), float(quote.get("ask", 0))
            if not 0 < bid <= ask:
                continue
            sign = _direction_sign(p["direction"])
            slip = positive_env("PAPER_SLIPPAGE_PCT", .05, 0, .5) / 100
            exit_px = (bid if sign == 1 else ask) * (1 - sign * slip)
            if exit_px <= 0:
                continue
            with self.db:
                self.db.execute(
                    "UPDATE paper_positions SET last_exit_px=?, last_mark_at=? WHERE id=? AND status='OPEN'",
                    (exit_px, utcnow().isoformat(), p["id"]),
                )
            opened = datetime.fromisoformat(p["opened_at"])
            elapsed_hours = max(0, (utcnow() - opened).total_seconds() / 3600)
            if sign * (exit_px - p["stop_px"]) <= 0:
                reason = "STOP_ATINGIDO"
            elif sign * (exit_px - p["take_px"]) >= 0:
                reason = "TAKE_ATINGIDO"
            elif elapsed_hours >= positive_env("PAPER_MAX_HOLD_HOURS", 72, 1, 720):
                reason = "PRAZO_ENCERRADO"
            else:
                continue
            gross = sign * (exit_px - p["entry_px"]) * p["quantity"]
            exit_fee = exit_px * p["quantity"] * positive_env("PAPER_FEE_PCT", .05, 0, .3) / 100
            returned = max(0.0, p["margin"] + gross - exit_fee)
            net = returned - p["margin"] - p["entry_fee"]
            if returned == 0:
                reason = "LIQUIDACAO_VIRTUAL"
            with self.db:
                self.db.execute("UPDATE paper_account SET cash=cash+? WHERE id=1", (returned,))
                self.db.execute(
                    """UPDATE paper_positions SET status='CLOSED',closed_at=?,exit_px=?,
                    exit_fee=?,pnl_net=?,close_reason=? WHERE id=? AND status='OPEN'""",
                    (utcnow().isoformat(), exit_px, exit_fee, net, reason, p["id"]),
                )
                snap = self.snapshot()
                self.db.execute(
                    "INSERT OR IGNORE INTO paper_outbox (key,content,created_at) VALUES (?,?,?)",
                    (f"close:{p['id']}", (
                        f"🔔 BOTIJA | FECHO VIRTUAL #{p['id']}\n"
                        f"{p['company']} ({p['ticker']}) | {p['coin']}\n"
                        f"Direção: {p['direction']} | Motivo: {reason}\n"
                        f"Entrada: {p['entry_px']:.6g} | Saída: {exit_px:.6g}\n"
                        f"Resultado estimado líquido: {net:+.2f} USDC\n"
                        f"Taxas simuladas: {p['entry_fee']+exit_fee:.3f} USDC\n"
                        f"Saldo disponível: {snap['cash']:.2f} USDC\n"
                        f"Lucro/prejuízo realizado acumulado: {snap['realized']:+.2f} USDC\n"
                        "SEM DINHEIRO REAL. Funding e condições reais de liquidação excluídos."
                    ), utcnow().isoformat()),
                )
            self.queue_ten_trade_report()
            events.append((p["id"], reason, net))
        return events
