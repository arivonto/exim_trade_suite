"""Standalone reference implementation for Exim costing, not wired into RC01."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP, localcontext
import re

ZERO = Decimal("0")
ONE = Decimal("1")
STAGES = ("exw", "fob", "cfr", "cif", "landed")
PARTIES = {"seller", "buyer", "information"}
EVIDENCE = {"verified", "estimated"}


class CostError(ValueError):
    pass


def number(value, field):
    # A float has already lost source decimal precision.
    if isinstance(value, (bool, float)):
        raise CostError(f"{field}: expected a decimal, string or integer")
    try:
        result = Decimal(value)
    except (TypeError, ValueError, ArithmeticError) as err:
        raise CostError(f"{field}: invalid decimal") from err
    if not result.is_finite():
        raise CostError(f"{field}: must be finite")
    return result


@dataclass(frozen=True)
class Component:
    code: str
    amount: Decimal | str | int
    currency: str
    stage: str | None
    party: str
    behavior: str | None
    reference: str
    evidence: str
    expires_on: date | None = None
    applicable: bool = True


@dataclass(frozen=True)
class FX:
    rate: Decimal | str | int
    reference: str
    effective_on: date


def calculate(quantity, unit_price, currency, valuation_on, components, fx=None, quantum="0.01", required_codes=()):
    """FX quotes target currency per one unit of source currency."""
    count = number(quantity, "quantity")
    price = number(unit_price, "unit price")
    increment = number(quantum, "rounding increment")
    if count <= 0 or price < 0 or increment <= 0:
        raise CostError("Quantity and rounding increment must be positive; price cannot be negative.")
    if not isinstance(valuation_on, date) or not re.fullmatch(r"[A-Z]{3}", currency or ""):
        raise CostError("A valuation date and three-letter target currency are required.")
    fx = fx or {}
    with localcontext() as ctx:
        ctx.prec = 38
        def rounded(value):
            if value is None:
                return None
            return (value / increment).quantize(ONE, rounding=ROUND_HALF_UP) * increment

        ladder = dict.fromkeys(STAGES, ZERO)
        seen, readiness, covered = set(), set(), set()
        seller = fixed = variable = ZERO
        unallocated = False
        normalized = []
        for c in components:
            code = c.code.strip().casefold()
            if not code or code in seen:
                raise CostError("Each component needs a unique identifier.")
            seen.add(code)
            if not c.applicable:
                continue
            if (c.stage not in {*STAGES, None} or c.party not in PARTIES or
                    c.behavior not in {"fixed", "variable", None}):
                raise CostError(f"{c.code}: invalid stage, responsible party or cost behavior")
            if not c.reference.strip() or c.evidence not in EVIDENCE:
                raise CostError(f"{c.code}: evidence type and reference are required")
            if not re.fullmatch(r"[A-Z]{3}", c.currency or ""):
                raise CostError(f"{c.code}: invalid source currency")
            amount = number(c.amount, c.code)
            if amount < 0:
                raise CostError(f"{c.code}: cost must not be negative")
            quote = None
            rate = ONE
            if c.currency != currency:
                quote = fx.get((c.currency, currency))
                if not quote or not quote.reference.strip() or not isinstance(quote.effective_on, date):
                    raise CostError(f"{c.code}: missing referenced FX rate")
                rate = number(quote.rate, "FX rate")
                if rate <= 0 or quote.effective_on > valuation_on:
                    raise CostError(f"{c.code}: nonpositive or future FX rate")
            value = amount * rate
            normalized.append((c, value, quote))
            covered.add(code)
            if c.expires_on and c.expires_on < valuation_on:
                readiness.add("stale")
            if c.evidence == "estimated":
                readiness.add("estimated")
            if c.stage is not None and c.party != "information":
                ladder[c.stage] += value
            if c.party == "seller":
                seller += value
                if c.behavior == "fixed":
                    fixed += value
                elif c.behavior == "variable":
                    variable += value
                else:
                    unallocated = unallocated or value != ZERO

        running = ZERO
        stage_totals = {}
        for stage in STAGES:
            running += ladder[stage]
            stage_totals[stage] = rounded(running)
        revenue = count * price
        profit = revenue - seller
        unit_contribution = price - variable / count
        break_even = None
        break_even_reason = None
        if unallocated:
            break_even_reason = "UNCLASSIFIED_SELLER_COST"
        elif unit_contribution <= 0:
            break_even_reason = "NONPOSITIVE_UNIT_CONTRIBUTION"
        else:
            break_even = int((fixed / unit_contribution).to_integral_value(rounding=ROUND_CEILING))
        missing = tuple(sorted({name.strip().casefold() for name in required_codes} - covered))
        return {
            "stage_totals": stage_totals, "currency": currency,
            "revenue": rounded(revenue), "seller_cost": rounded(seller),
            "modeled_profit": rounded(profit),
            "margin_pct": profit / revenue * 100 if revenue else None,
            "seller_unit_cost": seller / count, "break_even_units": break_even,
            "break_even_reason": break_even_reason,
            "missing_components": missing,
            "readiness": "incomplete" if not normalized or missing else
                         "stale" if "stale" in readiness else
                         "estimated" if "estimated" in readiness else "verified",
            "components": tuple(normalized),
        }
