"""Disclosure control for the SBA term availability report, as locked in the plan.

This module sees aggregate counts only, never a loan or a borrower field. One comparison is one
system: its protected cells, the published totals that constrain them and the equations between them.
"""
import json
import math
import time
from collections import namedtuple
from contextlib import contextmanager
from functools import lru_cache
from itertools import chain, combinations, islice, permutations, product

# Only these texts may become a group label.
GROUPS = {"LoanStatus": ("CANCLD", "CHGOFF", "COMMIT", "EXEMPT", "PIF"), "RevolverStatus": ("0", "1")}
TERM_CATEGORIES = ("missing", "zero", "invalid", "not a multiple of 12")
TERMS = (*TERM_CATEGORIES, "multiple of 12")  # the last is never printed
UNUSABLE = TERM_CATEGORIES[:3]
EXIT_DATES = ("ChargeOffDate", "PaidInFullDate")
GAP_BINS = ("<=-13", "-12..-2", "-1..1", "2..12", ">=13")
EXIT_BINS = (*GAP_BINS, "not_computable")
SIDES = ("moved_to_charge_off", "all_other")
MINIMUM = 10  # positive counts below this are withheld
# Marks every withheld cell. Some are companions at or above the minimum, so it states no size.
HIDDEN = "suppressed"

TABLES = tuple(f"term_shares.{field}" for field in GROUPS)
LABELS = {f"term_shares.{field}": (*known, "missing", "other") for field, known in GROUPS.items()}
EXITS = {f"exit_gap.{field}": status for field, status in zip(EXIT_DATES, ("CHGOFF", "PIF"))}
CONTRAST, COVERAGE = "primary_contrast", "charged_off_coverage"
STATUS_TABLE = TABLES[0]
CHARGED_OFF_ROWS = (STATUS_TABLE, "CHGOFF", "rows")
DENOMINATOR, NUMERATOR = (COVERAGE, "denominator", None), (COVERAGE, "numerator", None)
BLOCKS = (*TABLES, *EXITS, CONTRAST, COVERAGE)

# A cell is (block, label, column). This tuple is the canonical order.
CELLS = (
    *((table, label, column) for table in TABLES for label in LABELS[table] for column in ("rows", *TERMS)),
    *((table, label, None) for table in EXITS for label in EXIT_BINS),
    *((CONTRAST, side, column) for column in ("qualifying", "clean") for side in SIDES),
    DENOMINATOR, NUMERATOR)
POSITION = {key: index for index, key in enumerate(CELLS)}

Rules = namedtuple("Rules", "minimum classify share proportion")
# ``fixed`` holds the exact value of everything the report prints outside the protected blocks.
Model = namedtuple("Model", "rules totals cells equations lines fixed", defaults=(None,))


def relation_members():
    """The conditional equations: (exit table, published name, exit cells, status cells)."""
    for table, status in EXITS.items():
        bins = [(table, label, None) for label in EXIT_BINS]
        yield table, "exits_equal_status_rows", bins, [(STATUS_TABLE, status, "rows")]
        yield (table, "not_computable_equals_unusable_terms", bins[-1:],
               [(STATUS_TABLE, status, column) for column in UNUSABLE])


def relations(cells):
    """Whether each conditional equation holds. Published, so that a second table must give the same answers."""
    found = {}
    for table, name, exits, group in relation_members():
        found.setdefault(table.split(".")[1], {})[name] = (sum(cells[key] for key in exits)
                                                           == sum(cells[key] for key in group))
    return found


def model(totals, cells, rules):
    """The exact counts of one comparison with the locked equations and lines over them."""
    cells = {key: cells[key] for key in CELLS}
    equations, lines = [], []
    for table in TABLES:
        rows = [(table, label, "rows") for label in LABELS[table]]
        equations.append((dict.fromkeys(rows, 1), totals["file_rows"]))
        lines.append(rows)
    lines.extend([(table, label, column) for label in LABELS[table]] for table in TABLES for column in TERMS)
    for table in TABLES:
        for label in LABELS[table]:
            terms = [(table, label, column) for column in TERMS]
            equations.append(({**dict.fromkeys(terms, 1), (table, label, "rows"): -1}, 0))
            lines.append(terms)
    for column in TERMS:
        first, second = ([(table, label, column) for label in LABELS[table]] for table in TABLES)
        equations.append(({**dict.fromkeys(first, 1), **dict.fromkeys(second, -1)}, 0))
    lines.extend([(table, label, None) for label in EXIT_BINS] for table in EXITS)
    holds = relations(cells)
    for table, name, exits, group in relation_members():
        if holds[table.split(".")[1]][name]:
            equations.append(({**dict.fromkeys(exits, 1), **dict.fromkeys(group, -1)}, 0))
    for column, total in (("qualifying", totals["qualifying"]), ("clean", totals["clean"])):
        sides = [(CONTRAST, side, column) for side in SIDES]
        equations.append((dict.fromkeys(sides, 1), total))
        lines.append(sides)
    return Model(rules, dict(totals), cells, equations, lines)


def smallest(report):
    """Choice of a companion: row totals last, then the smallest count, then canonical order."""
    return lambda key: (key[2] == "rows", report.cells[key], POSITION[key])


def primary(report):
    return {key for key in CELLS if 0 < report.cells[key] < MINIMUM}


def dependents(withheld):
    """Cells that must go with an already withheld cell."""
    for table in TABLES:
        for label in LABELS[table]:
            if (table, label, "rows") in withheld:
                withheld.update((table, label, column) for column in TERMS)
    if any((CONTRAST, side, "qualifying") in withheld for side in SIDES):
        withheld.update((CONTRAST, side, column) for side in SIDES for column in ("qualifying", "clean"))
    if withheld & {CHARGED_OFF_ROWS, DENOMINATOR, NUMERATOR}:
        withheld.update((DENOMINATOR, NUMERATOR))


def complement(report, withheld):
    """Steps 2 to 5: dependents, lines and links, repeated until nothing changes."""
    withheld, cells, order = set(withheld), report.cells, smallest(report)
    size = -1
    while size != len(withheld):
        size = len(withheld)
        dependents(withheld)
        for line in report.lines:
            while any(key in withheld and cells[key] for key in line):
                hidden = [key for key in line if key in withheld]
                printed = [key for key in line if key not in withheld]
                if not printed or len(hidden) > 1 and sum(cells[key] for key in hidden) >= MINIMUM:
                    break
                withheld.add(min(printed, key=order))
        for members, _ in report.equations:
            printed = [key for key in members if key not in withheld]
            if printed and len(members) - len(printed) == 1:
                withheld.add(min(printed, key=order))
    return withheld


def indicator(report, cells):
    """Whether charged-off coverage meets the minimum, falls below it or was skipped."""
    if not cells[DENOMINATOR]:
        return "skipped"
    return "below" if cells[NUMERATOR] < report.rules.minimum * cells[DENOMINATOR] else "meets"


def inequalities(report, omitted):
    """The locked constraints as (coefficients, upper limit) pairs."""
    totals = report.totals
    file_rows, at_risk, qualifying = totals["file_rows"], totals["at_risk"], totals["qualifying"]
    moved, clean = (CONTRAST, SIDES[0], "qualifying"), (CONTRAST, SIDES[0], "clean")
    other, other_clean = (CONTRAST, SIDES[1], "qualifying"), (CONTRAST, SIDES[1], "clean")
    usable = [(STATUS_TABLE, label, column) for label in LABELS[STATUS_TABLE] for column in TERMS
              if column not in UNUSABLE]
    found = [
        ({NUMERATOR: 1, DENOMINATOR: -1}, 0),
        ({DENOMINATOR: 1, CHARGED_OFF_ROWS: -1}, 0),
        ({CHARGED_OFF_ROWS: 1, DENOMINATOR: -1}, file_rows - at_risk),
        ({DENOMINATOR: 1, NUMERATOR: -1}, at_risk - qualifying),
        ({moved: 1, NUMERATOR: 1}, qualifying),
        ({clean: 1, moved: -1}, 0),
        ({other_clean: 1, other: -1}, 0),
        (dict.fromkeys(usable, -1), -totals["clean"]),
        *((dict.fromkeys(((table, label, None) for label in EXIT_BINS), 1), file_rows) for table in EXITS)]
    least, shown = report.rules.minimum, indicator(report, report.cells)
    below = ({NUMERATOR: least.denominator, DENOMINATOR: -least.numerator}, -1)
    meets = ({DENOMINATOR: least.numerator, NUMERATOR: -least.denominator}, 0)
    if COVERAGE in omitted:
        # The indicator goes with its block, but the published reason can still say which side it is on.
        _, reason = classification(report, report.cells)
        if reason == "no_change":
            found.append(meets)
        elif reason == "coverage_below_minimum" and qualifying >= least * at_risk:
            found.append(below)
    else:
        if shown == "skipped":
            found.append(({DENOMINATOR: 1}, 0))
        elif shown == "meets":
            found += [({DENOMINATOR: -1}, -1), meets]
        else:
            found += [({DENOMINATOR: -1}, -1), below]
    return found


def feasible(report, cells, omitted):
    """Whether whole, non-negative counts satisfy every equation and constraint."""
    def total(members):
        return sum(factor * cells[key] for key, factor in members.items())

    return (all(type(count) is int and count >= 0 for count in cells.values())
            and all(total(members) == value for members, value in report.equations)
            and all(total(members) <= limit for members, limit in inequalities(report, omitted)))


def publish(report, cells, withheld, omitted):
    """The protected sections of the public report for these counts and disclosure decisions."""
    rules = report.rules

    def shown(key):
        return HIDDEN if key in withheld else cells[key]

    def share(top, bottom):
        return None if top in withheld or bottom in withheld else rules.share(cells[top], cells[bottom])

    def block(name, render):
        return {"status": "omitted", "reason": omitted[name]} if name in omitted else render()

    def terms(table):
        return {label: {"rows": shown((table, label, "rows")),
                        **{column: {"count": shown((table, label, column)),
                                    "share": share((table, label, column), (table, label, "rows"))}
                           for column in TERM_CATEGORIES}}
                for label in LABELS[table]}

    def exits(table):
        return {"bins": {label: shown((table, label, None)) for label in GAP_BINS},
                "not_computable": shown((table, "not_computable", None))}

    def side(name):
        loans, changed = (CONTRAST, name, "qualifying"), (CONTRAST, name, "clean")
        statistics = ({"share": None, "interval_95": None} if loans in withheld or changed in withheld
                      else rules.proportion(cells[changed], cells[loans]))
        return {"qualifying": shown(loans), "clean": shown(changed), **statistics}

    return {
        "charged_off": block(COVERAGE, lambda: {
            "numerator": shown(NUMERATOR), "denominator": shown(DENOMINATOR),
            "share": share(NUMERATOR, DENOMINATOR), "indicator": indicator(report, cells)}),
        "contrast": block(CONTRAST, lambda: {name: side(name) for name in SIDES}),
        "term_shares": {table.split(".")[1]: block(table, lambda: terms(table)) for table in TABLES},
        "exit_gap": {table.split(".")[1]: block(table, lambda: exits(table)) for table in EXITS},
        "relations": ({"status": "omitted", "reason": REASONS[INCOMPLETE]} if omitted.keys() >= set(BLOCKS)
                      else relations(cells))}


def classification(report, cells):
    """The class and reason the locked order gives these counts."""
    totals = report.totals
    found = {"qualifying": totals["qualifying"], "at_risk": totals["at_risk"], "clean": totals["clean"],
             "ambiguous": totals["ambiguous"], "qualifying_charged_off": cells[NUMERATOR],
             "at_risk_charged_off": cells[DENOMINATOR]}
    return report.rules.classify(found, report.rules.minimum)


def validate_witness(report, withheld, omitted, witness, target):
    """Whether a second table is feasible, differs at the target and publishes exactly what the exact one does.

    Independent of the search that proposed it.
    """
    exact = report.cells
    if set(witness) != set(exact) or witness[target] == exact[target]:
        return False
    if not feasible(report, witness, omitted):
        return False
    if any(witness[key] != exact[key] for key in CELLS if key not in withheld and key[2] != "multiple of 12"):
        return False
    return (publish(report, witness, withheld, omitted) == publish(report, exact, withheld, omitted)
            and classification(report, witness) == classification(report, exact))


FOUND, UNIQUE, INCOMPLETE = "witness_found", "exhaustive_no_witness", "search_incomplete"

IMPLICIT = frozenset(key for key in CELLS if key[2] == "multiple of 12")
# Numerator, denominator or both, by one.
COVERAGE_MOVES = tuple({key: change for key, change in ((DENOMINATOR, d), (NUMERATOR, n)) if change}
                       for d, n in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1)))


def merged(first, second):
    total = dict(first)
    for key, change in second.items():
        total[key] = total.get(key, 0) + change
    return {key: change for key, change in total.items() if change}


def one_loan_moves():
    """The six locked exchanges, before the linked exit and coverage cells."""
    for table in TABLES:
        for giver, taker in permutations(LABELS[table], 2):
            for column in TERMS:
                yield {(table, giver, "rows"): -1, (table, giver, column): -1,
                       (table, taker, "rows"): 1, (table, taker, column): 1}
    for table in TABLES:
        for first, second in combinations(LABELS[table], 2):
            for old, new in permutations(TERMS, 2):
                yield {(table, first, old): -1, (table, first, new): 1,
                       (table, second, new): -1, (table, second, old): 1}
    for status, revolver in product(LABELS[TABLES[0]], LABELS[TABLES[1]]):
        for old, new in permutations(TERMS, 2):
            yield {(TABLES[0], status, old): -1, (TABLES[0], status, new): 1,
                   (TABLES[1], revolver, old): -1, (TABLES[1], revolver, new): 1}
    for table in EXITS:
        for old, new in permutations(EXIT_BINS, 2):
            yield {(table, old, None): -1, (table, new, None): 1}
    yield from COVERAGE_MOVES
    for giver, taker in permutations(SIDES):
        for columns in (("qualifying",), ("clean",), ("qualifying", "clean")):
            yield {(CONTRAST, side, column): change for column in columns
                   for side, change in ((giver, -1), (taker, 1))}


def with_linked_cells(move):
    """Every way the exit and coverage cells can follow a change in CHGOFF or PIF loans."""
    variants = [move]
    for table, status in EXITS.items():
        rows = move.get((STATUS_TABLE, status, "rows"), 0)
        unusable = sum(move.get((STATUS_TABLE, status, column), 0) for column in UNUSABLE)
        if rows:
            follows = [{(table, label, None): rows} for label in EXIT_BINS]
        elif unusable:
            follows = [{(table, "not_computable", None): unusable, (table, label, None): -unusable}
                       for label in GAP_BINS]
        else:
            continue
        variants = [merged(variant, follow) for variant in variants for follow in (*follows, {})]
    if move.get(CHARGED_OFF_ROWS):
        variants = [merged(variant, follow) for variant in variants for follow in ({}, *COVERAGE_MOVES)]
    return variants


@lru_cache(maxsize=1)
def every_exchange():
    """All exchanges with their linked cells in the fixed order, and the same list for each cell they touch."""
    everywhere = [candidate for move in one_loan_moves() for candidate in with_linked_cells(move)]
    touching = {cell: [] for cell in CELLS}
    for candidate in everywhere:
        for cell in candidate:
            touching[cell].append(candidate)
    return everywhere, touching


def exchanges(withheld, target=None):
    """Candidate changes that move the target, or any cell, and no printed one, in a fixed order. Reads no count."""
    hidden = set(withheld) | IMPLICIT
    everywhere, touching = every_exchange()
    return filter(hidden.issuperset, everywhere if target is None else touching[target])


# Candidates one search for one withheld count may use, fixed by the plan before any real data was seen.
SEARCH_BUDGET = 2_000


class TimeLimitReached(BaseException):
    """The clock ran out. Not an Exception, so that no broad handler can turn it into a result."""


LIMIT = [math.inf]


@contextmanager
def time_limit(seconds):
    """Stop everything inside the block once the time is up. The algorithm never reads the clock otherwise."""
    LIMIT.append(time.monotonic() + seconds)
    try:
        yield
    finally:
        LIMIT.pop()


def checkpoint():
    if LIMIT[-1] < math.inf and time.monotonic() > LIMIT[-1]:
        raise TimeLimitReached


class Budget:
    """What may still be tried for one withheld count. A candidate is one proposed table or one set of ranges."""

    def __init__(self):
        self.left = SEARCH_BUDGET

    def spend(self, candidates=1):
        """Pay for candidates before trying them. False when they are not affordable."""
        checkpoint()
        if candidates > self.left:
            return False
        self.left -= candidates
        return True


class Ledger:
    """The budgets of one evaluation of steps 1 to 11: one for each count, never renewed."""

    def __init__(self):
        self.budgets = {}

    def of(self, target):
        return self.budgets.setdefault(target, Budget())


def by_exchange(report, withheld, omitted, target, budget, most=None):
    """The first valid table one locked exchange away.

    The outcome is None when every exchange, or the ``most`` allowed, was tried and the search may go on.
    """
    for delta in islice(exchanges(withheld, target), most):
        if not budget.spend():
            return INCOMPLETE, None
        witness = dict(report.cells)
        for key, change in delta.items():
            witness[key] += change
        if validate_witness(report, withheld, omitted, witness, target):
            return FOUND, witness
    return None, None


def search(report, withheld, omitted, target, budget):
    """Look for a second table for one withheld count. Returns the outcome and the table, never published.

    Only a validated table passes. Running out of budget, or any failure, is unknown.
    """
    try:
        outcome, witness = by_exchange(report, withheld, omitted, target, budget)
        if outcome is not None:
            return outcome, witness
        if proven_unique(report.equations, inequalities(report, omitted), domains(report, withheld), target,
                         report.cells[target], budget):
            return UNIQUE, None
    except Exception:  # deliberately broad: a solver failure must never pass or publish anything
        pass
    return INCOMPLETE, None


def narrowed(limits, low, high):
    """Tighten whole-number bounds until no constraint tightens them further. False if none can hold."""
    changed = True
    while changed:
        checkpoint()
        changed = False
        for members, limit in limits:
            least = sum(factor * (low[key] if factor > 0 else high[key]) for key, factor in members.items())
            for key, factor in members.items():
                room = limit - least + factor * (low[key] if factor > 0 else high[key])
                if factor > 0 and room // factor < high[key]:
                    high[key], changed = room // factor, True
                elif factor < 0 and -(room // -factor) > low[key]:
                    low[key], changed = -(room // -factor), True
                if low[key] > high[key]:
                    return False
    return True


def as_limits(equations, limits):
    """Every constraint as an upper limit; an equation is one in each direction."""
    return [*limits, *equations,
            *(({key: -factor for key, factor in members.items()}, -total) for members, total in equations)]


def proven_unique(equations, limits, domains, target, value, budget):
    """True only with a proof that every feasible table has this value at the target.

    Either the sound bounds meet, or the whole bounded domain is enumerated.
    """
    both_ways = as_limits(equations, limits)
    low = {key: bounds[0] for key, bounds in domains.items()}
    high = {key: bounds[1] for key, bounds in domains.items()}
    if not narrowed(both_ways, low, high):
        return False
    if low[target] == high[target]:
        return low[target] == value
    free = [key for key in low if low[key] < high[key]]
    if not budget.spend(math.prod(high[key] - low[key] + 1 for key in free)):
        return False
    for values in product(*(range(low[key], high[key] + 1) for key in free)):
        table = dict(low)
        table.update(zip(free, values))
        if table[target] != value and all(sum(factor * table[key] for key, factor in members.items()) <= limit
                                          for members, limit in both_ways):
            return False
    return True


def domains(report, withheld):
    """What a reader knows before using any equation: printed values, and nothing but a cap elsewhere."""
    hidden = set(withheld) | IMPLICIT

    def cap(key):
        if key[0] != CONTRAST:
            return report.totals["file_rows"]
        return report.totals["qualifying" if key[2] == "qualifying" else "clean"]

    return {key: (0, cap(key)) if key in hidden else (report.cells[key],) * 2 for key in CELLS}


REASONS = {UNIQUE: "not_protectable", INCOMPLETE: "search_incomplete"}
Decisions = namedtuple("Decisions", "withheld omitted unprotected")


def neighbours(report, target):
    """Cells that share a line or an equation with the target."""
    groups = [*report.lines, *(list(members) for members, _ in report.equations)]
    return {key for members in groups if target in members for key in members}


# Final check: the serialized report, with every block that was going to be removed already gone.
def solve(limits, low, high, exact, target, accept, budget):
    """Find a table that differs at the target, or prove by branch and bound that there is none.

    Starts from the exact table and only branches on a cell of a constraint that is still broken.
    Each step splits one cell's range into parts that together cover it, so exhausting them is a proof.
    """
    if not narrowed(limits, low, high):
        return INCOMPLETE, None  # the exact table always fits, so this is a failure and not a result
    pending = [(low, {**high, target: exact[target] - 1}), ({**low, target: exact[target] + 1}, high)]
    while pending:
        if not budget.spend():
            return INCOMPLETE, None
        low, high = map(dict, pending.pop())
        if low[target] > high[target] or not narrowed(limits, low, high):
            continue
        # The exact counts, moved only as far as the ranges demand.
        near = {key: min(max(exact[key], low[key]), high[key]) for key in low}
        broken = next((members for members, limit in limits
                       if sum(factor * near[key] for key, factor in members.items()) > limit), None)
        if broken is None:
            return (FOUND, near) if accept(near) else (INCOMPLETE, None)
        free = [key for key in broken if low[key] < high[key]]
        helps = [key for key in free if (low[key] < near[key] if broken[key] > 0 else near[key] < high[key])]
        key = (helps or free)[0]
        value = near[key]
        parts = [(low, {**high, key: value - 1}), ({**low, key: value}, {**high, key: value}),
                 ({**low, key: value + 1}, high)]
        # The last one is tried first: the side that eases the broken constraint. Empty parts are skipped.
        pending.extend(part for part in (parts[::-1] if broken[key] > 0 else parts) if part[0][key] <= part[1][key])
    return UNIQUE, None


def by_branching(report, withheld, omitted, target, budget):
    """A second table by branch and bound, first with no cell moving by more than one, then anywhere.

    Only the last search covers the whole domain, so only it can prove that there is none.
    """
    limits, exact = as_limits(report.equations, inequalities(report, omitted)), report.cells
    bounds = domains(report, withheld)
    for reach in (1, None):
        low = {key: least if reach is None else max(least, exact[key] - reach)
               for key, (least, _) in bounds.items()}
        high = {key: most if reach is None else min(most, exact[key] + reach)
                for key, (_, most) in bounds.items()}
        outcome, witness = solve(limits, low, high, exact, target,
                                 lambda table: validate_witness(report, withheld, omitted, table, target),
                                 budget)
        if outcome == FOUND:
            break
    return outcome, witness


def alternative(report, withheld, omitted, target, budget):
    """A validated second table for one hidden count, given exactly what these decisions publish.

    Exchanges first, for at most half of what is left of the budget, then branch and bound.
    """
    try:
        outcome, witness = by_exchange(report, withheld, omitted, target, budget, most=budget.left // 2)
        if outcome is not None:
            return outcome, witness
        return by_branching(report, withheld, omitted, target, budget)
    except Exception:  # deliberately broad, as in search
        return INCOMPLETE, None


def nearest_printed(report, withheld, omitted, target):
    """Printed cells the target depends on through the fewest constraints, passing hidden cells only."""
    groups = [*report.lines, *(list(members) for members, _ in report.equations),
              *(list(members) for members, _ in inequalities(report, omitted))]
    seen, reached = {target}, {target}
    while reached:
        reached = {key for members in groups if reached.intersection(members) for key in members} - seen
        seen |= reached
        if reached - withheld:
            return reached - withheld
    return set()


# Every field the report may hold. None marks what is checked elsewhere or, for the rules, copied from the plan.
QUALITY = {name: {"missing": None, "invalid": None} for name in ("GrossApproval", "InitialInterestRate")}
SECTIONS = {
    "classification": None, "reason": None, "at_risk": None, "rules": None, "contrast": None,
    "disclosure_control": {"unprotected": dict.fromkeys(BLOCKS)},
    "earlier_rows": {"total": None, "qualifying": None, "exclusions": None},
    "later_rows": dict.fromkeys(("total", "key_incomplete", "key_duplicated", "matched_to_earlier",
                                 "unmatched_later_only")),
    "coverage": {"overall": dict.fromkeys(("numerator", "denominator", "share")), "charged_off": None},
    "changes": {"clean": dict.fromkeys(("count", "denominator", "share", "interval_95")),
                "ambiguous": None, "ambiguous_share": None},
    "numeric_values": {"earlier": QUALITY, "later": QUALITY},
    "tier_2": {"earlier": None}}


class PublicationError(ValueError):
    """The serialized report is not what the exact analysis and the disclosure decisions allow."""


def bare_publication(report, view, unprotected):
    """The canonical text: everything steps 1 to 11 publish that depends on the counts of the model."""
    totals, (label, reason) = report.totals, classification(report, report.cells)
    return json.dumps({
        "classification": label, "reason": reason, "at_risk": totals["at_risk"],
        "earlier_rows": {"total": totals["file_rows"], "qualifying": totals["qualifying"]},
        "changes": {"clean": {"count": totals["clean"]}, "ambiguous": totals["ambiguous"]},
        "coverage": {"charged_off": view["charged_off"]}, "contrast": view["contrast"],
        "disclosure_control": {"unprotected": unprotected},
        "tier_2": {"earlier": tier_2(view)}}, sort_keys=True).encode()


def tier_2(view):
    return {name: view[name] for name in ("term_shares", "exit_gap", "relations")}


def hidden_cells(shown):
    """Protected cells that these published sections do not print, and the omitted blocks with their reasons."""
    blocks = {**{table: shown["term_shares"][table.split(".")[1]] for table in TABLES},
              **{table: shown["exit_gap"][table.split(".")[1]] for table in EXITS},
              CONTRAST: shown["contrast"], COVERAGE: shown["charged_off"]}
    omitted = {name: block["reason"] for name, block in blocks.items() if "status" in block}

    def value(key):
        name, label, column = key
        block = blocks[name]
        if name in TABLES:
            return block[label]["rows"] if column == "rows" else block[label][column]["count"]
        if name in EXITS:
            return block[label] if label == "not_computable" else block["bins"][label]
        return block[label][column] if name == CONTRAST else block[label]

    return {key for key in CELLS
            if key in IMPLICIT or key[0] in omitted or value(key) == HIDDEN}, omitted


def within(section, allowed):
    """Whether a section holds nothing but the allowed fields, at every level."""
    return allowed is None or (isinstance(section, dict) and all(
        name in allowed and within(value, allowed[name]) for name, value in section.items()))


def canonical(value):
    """Text that also tells 12 from 12.0 and True from 1."""
    return json.dumps(value, sort_keys=True)


def outside_blocks(section):
    """The published section without the protected blocks and the disclosure metadata."""
    rest = {name: value for name, value in section.items()
            if name not in ("contrast", "tier_2", "disclosure_control")}
    return {**rest, "coverage": {name: value for name, value in section["coverage"].items() if name != "charged_off"}}


def read_publication(text, report):
    """What a reader of the serialized report cannot see: hidden cells and omitted blocks.

    Everything the text does print must be what the exact counts give. The messages name nothing.
    """
    try:
        section = json.loads(text)
        shown = {"charged_off": section["coverage"]["charged_off"], "contrast": section["contrast"],
                 **section["tier_2"]["earlier"]}
        hidden, omitted = hidden_cells(shown)
        published = (section["earlier_rows"]["total"], section["at_risk"], section["earlier_rows"]["qualifying"],
                     section["changes"]["clean"]["count"], section["changes"]["ambiguous"],
                     section["classification"], section["reason"])
        statuses = section.get("disclosure_control", {}).get("unprotected", {})
        excluded = section["earlier_rows"].get("exclusions")
        known = (within(section, SECTIONS) and statuses.items() <= omitted.items()
                 # Each earlier row is excluded once or qualifies, so an extra count cannot hide here.
                 and (excluded is None or sum(excluded.values()) == published[0] - published[2]))
    except (KeyError, TypeError, ValueError, AttributeError):
        raise PublicationError("the serialized report cannot be read back") from None
    if not known:
        raise PublicationError("the serialized report has a field the disclosure model does not cover")
    totals = report.totals
    if published != (*(totals[name] for name in ("file_rows", "at_risk", "qualifying", "clean", "ambiguous")),
                     *classification(report, report.cells)):
        raise PublicationError("a published total or outcome differs from the exact analysis")
    if report.fixed is not None and canonical(outside_blocks(section)) != canonical(report.fixed):
        raise PublicationError("a published value outside the breakdowns differs from the exact analysis")
    if canonical(shown) != canonical(publish(report, report.cells, hidden, omitted)):
        raise PublicationError("a published breakdown differs from the exact analysis")
    if not primary(report) <= hidden:
        raise PublicationError("a count that must be withheld is printed")
    return hidden, omitted


def verify_publication(text, report, decisions):
    """Refuse a serialized report that hides, omits or says about its own protection anything but what was decided."""
    hidden, omitted = read_publication(text, report)
    control = json.loads(text).get("disclosure_control")
    if (hidden != decisions.withheld | IMPLICIT or omitted != decisions.omitted or canonical(control) != canonical(
            {"unprotected": decisions.unprotected})):
        raise PublicationError("the serialized report does not follow the disclosure decisions")


def protect(report, render=None):
    """Steps 1 to 11: which cells are withheld, which blocks are omitted and which stay unprotected.

    ``render`` turns the published view into the serialized report, which the final check reads back.
    """
    render = render or (lambda view: bare_publication(report, view, {}))
    withheld, omitted, ledger = primary(report), {}, Ledger()
    unfinished = set()  # blocks for which any search was incomplete, even if a later one passed

    def omit(block, outcome):
        omitted[block] = REASONS[outcome]
        withheld.update(key for key in CELLS if key[0] == block)

    def first_failure():
        """Step 6: the first count still in the report that does not pass, with its outcome."""
        for target in CELLS:
            if target in withheld and report.cells[target] and target[0] not in omitted:
                outcome, _ = search(report, withheld, omitted, target, ledger.of(target))
                if outcome != FOUND:
                    if outcome == INCOMPLETE:
                        unfinished.add(target[0])
                    return target, outcome

    def finished():
        """Steps 10 and 11: None if the report changed, else the blocks that stay unprotected."""
        hidden, gone = read_publication(render(publish(report, report.cells, withheld, omitted)), report)
        if hidden != withheld | IMPLICIT or gone != omitted:
            raise PublicationError("the serialized report does not follow the disclosure decisions")
        open_blocks = set()
        for target in CELLS:
            if target not in withheld or not report.cells[target]:
                continue
            outcome, _ = alternative(report, hidden, gone, target, ledger.of(target))
            if outcome == FOUND:
                continue
            if outcome == INCOMPLETE:
                unfinished.add(target[0])
            printed = nearest_printed(report, hidden, gone, target)
            if printed:
                withheld.add(min(printed, key=smallest(report)))
                return None
            unpublished = next((block for block in (target[0], COVERAGE) if block not in omitted), None)
            if unpublished:
                omit(unpublished, outcome)
                return None
            open_blocks.add(target[0])
        return open_blocks

    while True:
        withheld = complement(report, withheld)
        failure = first_failure()
        if failure is None:
            unprotected = finished()
            if unprotected is None:
                continue
            # One incomplete search for a block outweighs any number of proofs.
            omitted.update((block, REASONS[INCOMPLETE]) for block in unfinished.intersection(omitted))
            return Decisions(frozenset(withheld), omitted,
                             {block: omitted[block] for block in omitted if block in unprotected})
        target, outcome = failure
        printed = neighbours(report, target) - withheld
        if printed:
            withheld.add(min(printed, key=smallest(report)))
        else:
            omit(target[0], outcome)


# The Star Rule. Moves for one unprinted cell: the first ones and some spread evenly over the rest.
FIRST_MOVES, SPREAD_MOVES = 6, 12
Evaluation = namedtuple("Evaluation", "report decisions text")


@lru_cache(maxsize=256)
def moves(hidden):
    """The ordered moves for a set of unprinted cells, each followed by its inverse.

    The argument is all this function knows, so tables with the same text have the same moves.
    """
    listed, known, touching = [], set(), {cell: [] for cell in CELLS if cell in hidden}
    for move in exchanges(hidden):
        for cell in move:
            touching.setdefault(cell, []).append(move)
    for target in CELLS:
        if target not in hidden:
            continue
        offered = touching[target]
        step = max(1, len(offered) // SPREAD_MOVES)
        for move in (*offered[:FIRST_MOVES], *offered[::step][:SPREAD_MOVES]):
            for turned in (move, {cell: -change for cell, change in move.items()}):
                if frozenset(turned.items()) not in known:
                    known.add(frozenset(turned.items()))
                    listed.append(turned)
    return listed


def evaluate(report, render=None):
    """Steps 1 to 11 for one table, with budgets of its own, and the text they publish."""
    decisions = protect(report, render)
    view = publish(report, report.cells, decisions.withheld, decisions.omitted)
    return Evaluation(report, decisions, bare_publication(report, view, decisions.unprotected))


def need(cells, hidden):
    """Unprinted cells whose count must be able to differ. A never printed one matters only while it is small."""
    return [cell for cell in CELLS if cell in hidden and cells[cell]
            and (cell not in IMPLICIT or cells[cell] < MINIMUM)]


class Star:
    """Good centres and the tables around them. Everything here depends on the text and on the table asked about."""

    def __init__(self, evaluation):
        self.evaluation = evaluation
        self.hidden = frozenset(evaluation.decisions.withheld | IMPLICIT)
        self.moves = moves(self.hidden)
        self.known = {}
        self.stuck = None

    def same_text(self, cells):
        """Whether a table is a state and gets the same text. A failed evaluation gives no text."""
        report, decisions, text = self.evaluation
        key = tuple(cells[cell] for cell in CELLS)
        if key not in self.known and not feasible(report, cells, decisions.omitted):
            return False
        if key not in self.known:
            other = model(report.totals, cells, report.rules)
            try:
                # Withholding only ever grows, so a table that hides a printed cell after step 5 is ruled out early.
                self.known[key] = (complement(other, primary(other)) <= self.hidden
                                   and evaluate(other).text == text)
            except Exception:  # deliberately broad, as in search
                self.known[key] = False
        return self.known[key]

    def moved(self, cells, move):
        """The table after one move, or None when it is not adjacent."""
        table = dict(cells)
        for cell, change in move.items():
            table[cell] += change
        return table if self.same_text(table) else None

    def adjacent(self, cells):
        for move in self.moves:
            table = self.moved(cells, move)
            if table is not None:
                yield table

    def good(self, cells, doubtful=None):
        """Adjacent tables that together change every needed count, or None when some count never changes.

        ``doubtful`` is a count to look at first. It saves time and cannot change whether the centre is good.
        """
        used, changed = [], set()
        for target in sorted(need(cells, self.hidden), key=lambda cell: cell != doubtful):
            if target in changed:
                continue
            for move in self.moves:
                table = self.moved(cells, move) if target in move else None
                if table is not None:
                    used.append(table)
                    changed.update(move)
                    break
            else:
                self.stuck = target
                return None
        return used

    def accepted(self):
        """A good centre at or next to the evaluated table with the tables it used, or None."""
        exact = self.evaluation.report.cells
        for centre in chain([exact], self.adjacent(exact)):
            used = self.good(centre, self.stuck)
            if used is not None:
                return centre, used
        return None


def decide(report, render=None):
    """Steps 1 to 13: the decisions the report is published with."""
    evaluation = evaluate(report, render)
    # Without any block the text does not hold the relations, and the Star Rule needs them there.
    if not evaluation.decisions.omitted.keys() >= set(BLOCKS) and Star(evaluation).accepted() is not None:
        return evaluation.decisions
    # The same for every table that falls back, so that it says nothing about the reason.
    everything = dict.fromkeys(BLOCKS, REASONS[INCOMPLETE])
    return Decisions(frozenset(CELLS), everything, everything)
