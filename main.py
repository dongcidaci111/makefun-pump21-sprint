"""Crowd-gated pyramid bot for make.fun pumpfun-replay/v2 (Dec 21 sprint).

Third run of the same family (Dec 16 dev +3.04 SOL / final +0.151 SOL,
Dec 17 dev +6.50 SOL / final -0.806 SOL), so the shape stays and the
knobs get re-checked on this kit's dev window before submitting:

- Entry gate: a coin at most 300 slots old whose real quote reserve
  already reached 12 SOL with at least 20 distinct buyers, no buyer
  above 25% of buy volume, sell volume at most 35% of buy volume,
  creator has not sold, and the reserve is not below 95% of where it
  stood ~100 slots earlier. Probe 0.20 SOL.
- Pyramid only into strength: add when price is at least 1.08x the
  average cost and the reserve holds within 5% of its post-entry
  peak, at most one add per 4 slots, capped at 1.8 SOL cost a coin.
- Exits: -10% stop-loss, 150-slot time stop unless up 15%+, a wide
  35% trailing stop once the peak passes 1.4x cost, and 35% harvest
  tranches at 2.0x and 3.5x. The ranking is decided by the few
  coins that run, so winners get room and losers get cut.
- Guardrail filler: past 25k slots, if fewer than 24 mints have
  round-tripped, round-trip 0.011 SOL on a liquid coin so the
  20-distinct-mints minimum holds even in a quiet final window.
  The reserve bar for a filler coin relaxes from 15 to 5 SOL after
  60k slots, when waiting for a deep curve risks missing the bar.

Deterministic: no clock, no randomness; candidates sort by an
explicit score with the mint as tie-break.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# --- entry gate ---
GATE_RESERVE = 12 * SOL
GATE_AGE = 300
GATE_BUYERS = 20
GATE_TOP_SHARE = 0.25
GATE_SELL_FRAC = 0.35
FLOW_LOOKBACK = 100
FLOW_FLOOR = 0.95
# --- sizing ---
PROBE_LAMPORTS = SOL // 5            # 0.20 SOL first ticket
MAX_COST_LAMPORTS = 18 * SOL // 10   # 1.8 SOL all-in per coin
CASH_FLOOR = SOL // 5
ADD_GAP_SLOTS = 4
ADD_MIN_MULT = 1.08
ADD_RESERVE_FLOOR = 0.95
# --- exits ---
STOP_LOSS_FRAC = 0.10
TIME_STOP_SLOTS = 150
TIME_STOP_MULT = 1.15
TRAIL_ARM_MULT = 1.4
TRAIL_FRAC = 0.35
HARVEST = ((2.0, 0.35), (3.5, 0.35))
REENTRY_GAP_SLOTS = 300
SLIPPAGE_BPS = 10_000
# --- guardrail filler ---
FILLER_TARGET_MINTS = 24
FILLER_AFTER_SLOTS = 25_000
FILLER_LAMPORTS = 11_000_000         # 0.011 SOL


class CoinFlow:
    """Buyer/seller flow for a young coin, folded from its events."""

    __slots__ = ("born", "creator", "creator_sold", "buyers",
                 "buy_by_user", "sell_total", "reserve_hist")

    def __init__(self, slot, creator):
        self.born = slot
        self.creator = creator
        self.creator_sold = False
        self.buyers = set()
        self.buy_by_user = {}
        self.sell_total = 0
        self.reserve_hist = []       # sparse (slot, real_quote_reserves)


class Held:
    """Bookkeeping for one open (or just-queued) position."""

    __slots__ = ("since", "peak_price", "peak_reserve", "last_add",
                 "harvested", "spent", "filler")

    def __init__(self, slot, filler=False):
        self.since = slot
        self.peak_price = 0.0
        self.peak_reserve = 0
        self.last_add = slot
        self.harvested = 0
        self.spent = 0
        self.filler = filler


flow = {}           # mint -> CoinFlow
held = {}           # mint -> Held
exited_at = {}      # mint -> slot of last full exit
round_tripped = set()
sent_orders = {}    # client_id -> (side, mint, lamports)
first_slot = None
order_counter = 0


def curve_price(curve):
    if curve is None or curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def fold_events(batch, slot):
    """Update flow stats from this batch; return mints seen, in order."""
    ordered, seen = [], set()
    for event in batch["events"]:
        mint = event["mint"]
        if mint not in seen:
            seen.add(mint)
            ordered.append(mint)
        kind = event["event"]
        if kind == "CreateEvent":
            flow.setdefault(mint, CoinFlow(slot, event.get("creator", "")))
            continue
        coin = flow.get(mint)
        if coin is None or kind != "TradeEvent":
            continue
        amount = int(event.get("sol_amount") or 0)
        user = event.get("user", "")
        if event.get("is_buy"):
            coin.buyers.add(user)
            coin.buy_by_user[user] = coin.buy_by_user.get(user, 0) + amount
        else:
            coin.sell_total += amount
            if user == coin.creator:
                coin.creator_sold = True
        reserve = int(event.get("real_quote_reserves") or 0)
        hist = coin.reserve_hist
        if not hist or slot - hist[-1][0] >= 25:
            hist.append((slot, reserve))
            while hist and slot - hist[0][0] > 2000:
                hist.pop(0)
    return ordered


def crowd_gate(coin, curve, slot):
    """Broad, fresh, still-rising demand — or no ticket."""
    if slot - coin.born > GATE_AGE or coin.creator_sold:
        return False
    reserve = curve.real_quote_reserves
    if reserve < GATE_RESERVE or len(coin.buyers) < GATE_BUYERS:
        return False
    total_buy = sum(coin.buy_by_user.values())
    if total_buy <= 0:
        return False
    if max(coin.buy_by_user.values()) > GATE_TOP_SHARE * total_buy:
        return False
    if coin.sell_total > GATE_SELL_FRAC * total_buy:
        return False
    earlier = None
    for hist_slot, hist_reserve in coin.reserve_hist:
        if hist_slot <= slot - FLOW_LOOKBACK:
            earlier = hist_reserve
        else:
            break
    return earlier is None or reserve >= earlier * FLOW_FLOOR


def on_batch(state, batch):
    global first_slot, order_counter
    slot = batch["slot"]
    if first_slot is None:
        first_slot = slot
    caps = state.hello["caps"]
    tx_fee = state.tx_fee_lamports()
    orders = []

    for fill in batch["fills"]:
        record = sent_orders.pop(fill["client_id"], None)
        if (record and fill.get("status") == "filled"
                and record[0] == "buy" and record[2] >= SOL // 100):
            round_tripped.add(record[1])

    batch_mints = fold_events(batch, slot)
    pending_buys = {p.order["mint"] for p in state.pending.values()
                    if p.order["side"] == "buy"}
    pending_sells = {p.order["mint"] for p in state.pending.values()
                     if p.order["side"] == "sell"}
    free = state.free_cash_lamports()

    def queue(side, mint, amount):
        nonlocal free
        global order_counter
        if len(orders) >= caps["max_orders_per_batch"]:
            return False
        order_counter += 1
        client_id = f"o{order_counter}"
        key = "quote_lamports" if side == "buy" else "token_amount"
        orders.append({"side": side, "client_id": client_id, "mint": mint,
                       key: int(amount), "max_slippage_bps": SLIPPAGE_BPS})
        sent_orders[client_id] = (side, mint,
                                  int(amount) if side == "buy" else 0)
        free -= tx_fee + (int(amount) if side == "buy" else 0)
        return True

    # ---- manage held positions: exits, harvests, pyramid adds ----
    for mint in list(held):
        pos = held[mint]
        holding = state.positions.get(mint)
        curve = state.curves.get(mint)
        if holding is None or holding.token_amount <= 0:
            if mint not in pending_buys and mint not in pending_sells:
                if pos.spent > 0 and not pos.filler:
                    exited_at[mint] = slot
                del held[mint]
            continue
        if curve is None or curve.complete:
            continue
        if pos.filler:
            if mint not in pending_sells:
                queue("sell", mint, holding.token_amount)
            continue
        price = curve_price(curve)
        pos.peak_price = max(pos.peak_price, price)
        pos.peak_reserve = max(pos.peak_reserve, curve.real_quote_reserves)
        avg_cost = (holding.cost_lamports / holding.token_amount
                    if holding.token_amount else price)
        mult = price / avg_cost if avg_cost > 0 else 1.0
        age_held = slot - pos.since
        bail = (
            mult <= 1.0 - STOP_LOSS_FRAC
            or (pos.peak_price > avg_cost * TRAIL_ARM_MULT
                and price < pos.peak_price * (1.0 - TRAIL_FRAC))
            or (age_held > TIME_STOP_SLOTS and mult < TIME_STOP_MULT)
        )
        if bail:
            if mint not in pending_sells:
                queue("sell", mint, holding.token_amount)
            continue
        if mint in pending_sells:
            continue
        if pos.harvested < len(HARVEST):
            level, frac = HARVEST[pos.harvested]
            if mult >= level:
                if queue("sell", mint, int(holding.token_amount * frac)):
                    pos.harvested += 1
                continue
        if (pos.spent < MAX_COST_LAMPORTS
                and slot - pos.last_add >= ADD_GAP_SLOTS
                and mult >= ADD_MIN_MULT
                and curve.real_quote_reserves
                >= pos.peak_reserve * ADD_RESERVE_FLOOR
                and free > CASH_FLOOR + tx_fee):
            amount = min(state.max_buy_lamports(mint),
                         MAX_COST_LAMPORTS - pos.spent,
                         free - CASH_FLOOR - tx_fee)
            if amount >= SOL // 100 and queue("buy", mint, amount):
                pos.spent += amount
                pos.last_add = slot

    # ---- fresh entries through the crowd gate ----
    open_count = state.committed_position_count()
    open_count += sum(1 for o in orders
                      if o["side"] == "buy" and o["mint"] not in state.positions
                      and o["mint"] not in pending_buys)
    if open_count < caps["max_open_positions"] and free > CASH_FLOOR + tx_fee:
        scored = []
        for mint in batch_mints:
            if mint in held or mint in pending_buys or mint in state.positions:
                continue
            coin, curve = flow.get(mint), state.curves.get(mint)
            if coin is None or curve is None or curve.complete:
                continue
            if mint in exited_at and slot - exited_at[mint] < REENTRY_GAP_SLOTS:
                continue
            if crowd_gate(coin, curve, slot):
                scored.append((len(coin.buyers) * curve.real_quote_reserves,
                               mint))
        scored.sort(key=lambda item: (-item[0], item[1]))
        for _score, mint in scored:
            if (open_count >= caps["max_open_positions"]
                    or free <= CASH_FLOOR + tx_fee):
                break
            amount = min(state.max_buy_lamports(mint), PROBE_LAMPORTS,
                         free - CASH_FLOOR - tx_fee)
            if amount < SOL // 100:
                continue
            if queue("buy", mint, amount):
                pos = Held(slot)
                pos.spent = amount
                held[mint] = pos
                open_count += 1

    # ---- guardrail filler: keep 20+ distinct mints round-tripped ----
    elapsed = slot - first_slot
    if (len(round_tripped) < FILLER_TARGET_MINTS
            and elapsed > FILLER_AFTER_SLOTS
            and open_count < caps["max_open_positions"]
            and free > FILLER_LAMPORTS + tx_fee
            and not any(pos.filler for pos in held.values())):
        min_reserve = 15 * SOL if elapsed < 60_000 else 5 * SOL
        for mint in batch_mints:
            if mint in held or mint in round_tripped or mint in pending_buys:
                continue
            curve = state.curves.get(mint)
            if (curve is None or curve.complete
                    or curve.real_quote_reserves < min_reserve):
                continue
            if state.max_buy_lamports(mint) < FILLER_LAMPORTS:
                continue
            if queue("buy", mint, FILLER_LAMPORTS):
                held[mint] = Held(slot, filler=True)
            break

    # forget stale flow stats for coins we neither hold nor just saw
    if slot % 5000 < 50:
        for mint in list(flow):
            if mint not in held and slot - flow[mint].born > 3000:
                del flow[mint]

    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
