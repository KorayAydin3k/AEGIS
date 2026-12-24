"""The Star Rule judged by exhaustive enumeration.

This oracle is written from the plan. It has its own moves, neighbours, good centres and acceptance, and it lists
every feasible table itself. The text of a table comes from the program, because steps 1 to 11 define it. What the
text prints, and what steps 1 to 5 must withhold, the oracle works out on its own.
"""
import collections
import itertools
import json
import os
import random
import sys
import types
import unittest
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))
import sba_term_availability as audit  # noqa: E402
import sba_term_disclosure as program  # noqa: E402

PLAN = json.loads((ROOT / "benchmarks/sba_term_availability_plan.json").read_bytes())
RULE = PLAN["privacy"]["disclosure_control"]["star_rule"]
STATUS, REVOLVER = "term_shares.LoanStatus", "term_shares.RevolverStatus"
EXIT_OF = {"exit_gap.ChargeOffDate": "CHGOFF", "exit_gap.PaidInFullDate": "PIF"}
CONTRAST, COVER = "primary_contrast", "charged_off_coverage"
SIDES = ("moved_to_charge_off", "all_other")
BOTH_COUNTS = ((COVER, "denominator", None), (COVER, "numerator", None))


class Shape:
    """Which labels exist. The full shape is the plan's; small ones allow every table to be listed."""

    def __init__(self, statuses, revolvers, terms, unusable, gaps):
        self.groups = {STATUS: statuses, REVOLVER: revolvers}
        self.terms, self.unusable, self.gaps = terms, unusable, gaps
        self.cells = [(table, label, column) for table in self.groups for label in self.groups[table]
                      for column in ("rows", *terms)]
        self.cells += [(table, label, None) for table in EXIT_OF for label in (*gaps, "not_computable")]
        self.cells += [(CONTRAST, side, column) for column in ("qualifying", "clean") for side in SIDES]
        self.cells += BOTH_COUNTS
        self.every_exchange = list(self.exchanges())

    def never_printed(self, cell):
        return cell[2] == "multiple of 12"

    # Moves, as the plan words them under star_rule.moves.

    def exchanges(self):
        """Every listed exchange with its linked variants, in the plan's order."""
        for table, labels in self.groups.items():
            for giver, taker in itertools.permutations(labels, 2):
                for term in self.terms:
                    yield from self.variants({(table, giver, "rows"): -1, (table, giver, term): -1,
                                              (table, taker, "rows"): 1, (table, taker, term): 1})
        for table, labels in self.groups.items():
            for one, other in itertools.combinations(labels, 2):
                for old, new in itertools.permutations(self.terms, 2):
                    yield from self.variants({(table, one, old): -1, (table, one, new): 1,
                                              (table, other, new): -1, (table, other, old): 1})
        for status in self.groups[STATUS]:
            for revolver in self.groups[REVOLVER]:
                for old, new in itertools.permutations(self.terms, 2):
                    yield from self.variants({(STATUS, status, old): -1, (STATUS, status, new): 1,
                                              (REVOLVER, revolver, old): -1, (REVOLVER, revolver, new): 1})
        for table in EXIT_OF:
            for giver, taker in itertools.permutations((*self.gaps, "not_computable"), 2):
                yield {(table, giver, None): -1, (table, taker, None): 1}
        yield from self.coverage()
        for giver, taker in (SIDES, SIDES[::-1]):
            for columns in (["qualifying"], ["clean"], ["qualifying", "clean"]):
                yield {(CONTRAST, side, column): change for column in columns
                       for side, change in ((giver, -1), (taker, 1))}

    def coverage(self):
        denominator, numerator = BOTH_COUNTS
        for sizes in ({denominator: 1}, {numerator: 1}, {denominator: 1, numerator: 1}):
            yield dict(sizes)
            yield {cell: -change for cell, change in sizes.items()}

    def variants(self, base):
        choices = []
        for table, status in EXIT_OF.items():
            rows = base.get((STATUS, status, "rows"), 0)
            unusable = sum(base.get((STATUS, status, term), 0) for term in self.unusable)
            if rows:
                choices.append([{(table, label, None): rows} for label in (*self.gaps, "not_computable")] + [{}])
            elif unusable:
                choices.append([{(table, "not_computable", None): unusable, (table, label, None): -unusable}
                                for label in self.gaps] + [{}])
        if base.get((STATUS, "CHGOFF", "rows")):
            choices.append([{}, *self.coverage()])
        for extra in itertools.product(*choices):
            yield {**base, **{cell: change for part in extra for cell, change in part.items()}}

    def moves(self, hidden):
        """The ordered list M for a set of cells that the text does not print."""
        inside = [move for move in self.every_exchange if hidden.issuperset(move)]
        listed = []
        for cell in self.cells:
            if cell in hidden:
                touching = [move for move in inside if cell in move]
                step = max(1, len(touching) // RULE["moves"]["spread"])
                for move in touching[:RULE["moves"]["first"]] + touching[::step][:RULE["moves"]["spread"]]:
                    listed += [move, {c: -change for c, change in move.items()}]
        return [dict(move) for move in dict.fromkeys(tuple(sorted(move.items(), key=repr)) for move in listed)]

    # Steps 1 to 5, as the plan words them.

    def five_steps(self, count, minimum):
        """The cells that primary suppression, dependents, lines and links withhold."""
        place = {cell: i for i, cell in enumerate(self.cells)}
        smallest = lambda cells: min(cells, key=lambda cell: (cell[2] == "rows", count[cell], place[cell]))
        tables = self.groups.items()
        rows = [[(table, label, "rows") for label in labels] for table, labels in tables]
        columns = {(table, term): [(table, label, term) for label in labels]
                   for table, labels in tables for term in self.terms}
        terms = [[(table, label, term) for term in self.terms] for table, labels in tables for label in labels]
        exits = [[(table, label, None) for label in (*self.gaps, "not_computable")] for table in EXIT_OF]
        sides = [[(CONTRAST, side, column) for side in SIDES] for column in ("qualifying", "clean")]
        lines = [*rows, *columns.values(), *terms, *exits, *sides]
        links = [*rows, *([*group, (*group[0][:2], "rows")] for group in terms),
                 *([*columns[STATUS, term], *columns[REVOLVER, term]] for term in self.terms)]
        for cells, status in zip(exits, EXIT_OF.values()):
            for left, right in ((cells, [(STATUS, status, "rows")]),
                                (cells[-1:], [(STATUS, status, term) for term in self.unusable])):
                if sum(count[cell] for cell in left) == sum(count[cell] for cell in right):
                    links.append(left + right)
        links += sides
        gone = {cell for cell in self.cells if 1 <= count[cell] < minimum}
        while True:
            before = len(gone)
            gone |= {cell for group in terms if (*group[0][:2], "rows") in gone for cell in group}
            if gone & set(sides[0]):
                gone |= {cell for side in sides for cell in side}
            if gone & {(STATUS, "CHGOFF", "rows"), *BOTH_COUNTS}:
                gone |= set(BOTH_COUNTS)
            for line in lines:
                while any(cell in gone and count[cell] for cell in line):
                    out = [cell for cell in line if cell in gone]
                    left = [cell for cell in line if cell not in gone]
                    if not left or (len(out) >= 2 and sum(count[cell] for cell in out) >= minimum):
                        break
                    gone.add(smallest(left))
            for link in links:
                left = [cell for cell in link if cell not in gone]
                if left and len(link) - len(left) == 1:
                    gone.add(smallest(left))
            if len(gone) == before:
                return gone

    def printed(self, text):
        """What a reader finds in the text: the count of every cell that is printed."""
        section = json.loads(text)
        found, tier_2 = {}, section["tier_2"]["earlier"]
        for table in self.groups:
            block = tier_2["term_shares"][table.split(".")[1]]
            for label, row in {} if "status" in block else block.items():
                found[table, label, "rows"] = row["rows"]
                found.update({(table, label, term): row[term]["count"] for term in self.terms if term in row})
        for table in EXIT_OF:
            block = tier_2["exit_gap"][table.split(".")[1]]
            for label, value in {} if "status" in block else {
                    **block["bins"], "not_computable": block["not_computable"]}.items():
                found[table, label, None] = value
        for side, row in {} if "status" in section["contrast"] else section["contrast"].items():
            found.update({(CONTRAST, side, column): row[column] for column in ("qualifying", "clean")})
        coverage = section["coverage"]["charged_off"]
        if "status" not in coverage:
            found.update({(COVER, name, None): coverage[name] for name in ("denominator", "numerator")})
        return {cell: value for cell, value in found.items() if value != "suppressed"}

    # States, listed one by one.

    def tables(self, file_rows, at_risk, qualifying, clean, free_exits):
        statuses, revolvers = self.groups[STATUS], self.groups[REVOLVER]
        for flat in parts(file_rows, len(statuses) * len(self.terms)):
            status = {label: flat[i * len(self.terms):(i + 1) * len(self.terms)] for i, label in enumerate(statuses)}
            by_term = [sum(status[label][i] for label in statuses) for i in range(len(self.terms))]
            if clean > sum(n for n, term in zip(by_term, self.terms) if term not in self.unusable):
                continue
            for columns in itertools.product(*(list(parts(total, len(revolvers))) for total in by_term)):
                cells = {}
                for table, rows in ((STATUS, status), (REVOLVER, dict(zip(revolvers, zip(*columns))))):
                    for label, counts in rows.items():
                        cells[table, label, "rows"] = sum(counts)
                        cells.update({(table, label, term): n for term, n in zip(self.terms, counts)})
                for exits in itertools.product(*(self.exit_choices(status[s], file_rows, free_exits)
                                                 for s in EXIT_OF.values())):
                    for table, counts in zip(EXIT_OF, exits):
                        cells.update({(table, label, None): n for label, n in
                                      zip((*self.gaps, "not_computable"), counts)})
                    yield from self.rest(cells, file_rows, at_risk, qualifying, clean)

    def exit_choices(self, counts, file_rows, free):
        if free:
            width = len(self.gaps) + 1
            return [split for total in range(file_rows + 1) for split in parts(total, width)]
        unusable = sum(n for n, term in zip(counts, self.terms) if term in self.unusable)
        return [(*split, unusable) for split in parts(sum(counts) - unusable, len(self.gaps))]

    def rest(self, cells, file_rows, at_risk, qualifying, clean):
        rows = cells[STATUS, "CHGOFF", "rows"]
        for denominator in range(max(0, rows - (file_rows - at_risk)), rows + 1):
            for numerator in range(max(0, denominator - (at_risk - qualifying)), denominator + 1):
                for moved in range(qualifying - numerator + 1):
                    for changed in range(max(0, clean - qualifying + moved), min(moved, clean) + 1):
                        yield {**cells, **dict(zip(BOTH_COUNTS, (denominator, numerator))),
                               (CONTRAST, SIDES[0], "qualifying"): moved, (CONTRAST, SIDES[0], "clean"): changed,
                               (CONTRAST, SIDES[1], "qualifying"): qualifying - moved,
                               (CONTRAST, SIDES[1], "clean"): clean - changed}


def parts(total, width):
    if width == 1:
        yield (total,)
        return
    for first in range(total + 1):
        for others in parts(total - first, width - 1):
            yield (first, *others)


def random_counts(shape, chance, small):
    """Counts of random loans, tallied here."""
    totals = dict.fromkeys(("file_rows", "at_risk", "qualifying", "clean", "ambiguous"), 0)
    count = dict.fromkeys(shape.cells, 0)
    for _ in range(chance.randint(1, 6) if small else chance.randint(4, 16)):
        loans = chance.choice((1, 1, 2, 3, 5, 9, 10, 11) if small else (1, 4, 9, 10, 25, 80, 300))
        status, term = chance.choice(shape.groups[STATUS]), chance.choice((*shape.terms, *shape.terms[-1:] * 3))
        at_risk = chance.random() < 0.85
        qualifies = at_risk and chance.random() < 0.85
        clean = qualifies and term not in shape.unusable and chance.random() < 0.2
        moved = qualifies and status != "CHGOFF" and chance.random() < 0.2
        for name, counted in (("file_rows", True), ("at_risk", at_risk), ("qualifying", qualifies), ("clean", clean)):
            totals[name] += loans * counted
        for table, label in ((STATUS, status), (REVOLVER, chance.choice(shape.groups[REVOLVER]))):
            count[table, label, "rows"] += loans
            count[table, label, term] += loans
        for table, name in EXIT_OF.items():
            if status == name or chance.random() < 0.03:
                usable = term not in shape.unusable
                gap = chance.choice((*shape.gaps, "not_computable")) if usable else "not_computable"
                count[table, gap, None] += loans
        side = SIDES[0] if moved else SIDES[1]
        count[CONTRAST, side, "qualifying"] += loans * qualifies
        count[CONTRAST, side, "clean"] += loans * clean
        if status == "CHGOFF":
            count[BOTH_COUNTS[0]] += loans * at_risk
            count[BOTH_COUNTS[1]] += loans * qualifies
    return totals, count


def small_program(statuses, revolvers, minimum):
    """The program's steps with fewer labels and a lower threshold, so that small tables show every pattern."""
    source = (ROOT / "benchmarks/sba_term_disclosure.py").read_text(encoding="utf-8")
    for old, new in (
            ('{"LoanStatus": ("CANCLD", "CHGOFF", "COMMIT", "EXEMPT", "PIF"), "RevolverStatus": ("0", "1")}',
             repr({"LoanStatus": statuses, "RevolverStatus": revolvers})),
            ('TERM_CATEGORIES = ("missing", "zero", "invalid", "not a multiple of 12")',
             'TERM_CATEGORIES = ("missing",)'),
            ("TERM_CATEGORIES[:3]", "TERM_CATEGORIES[:1]"),
            ('GAP_BINS = ("<=-13", "-12..-2", "-1..1", "2..12", ">=13")', 'GAP_BINS = ("in",)'),
            ('(*known, "missing", "other")', "tuple(known)"), ("MINIMUM = 10 ", f"MINIMUM = {minimum} ")):
        if source.count(old) != 1:
            raise AssertionError(old)
        source = source.replace(old, new)
    module = types.ModuleType("small_sba_term_disclosure")
    exec(compile(source, module.__name__, "exec"), module.__dict__)
    return module


class Universe:
    """Every table with given published totals, the text of each and the oracle's own verdict on it."""

    def __init__(self, statuses, revolvers, minimum, totals, free_exits=False):
        self.shape = Shape(statuses, revolvers, ("missing", "multiple of 12"), ("missing",), ("in",))
        self.minimum, self.module = minimum, small_program(statuses, revolvers, minimum)
        self.rules = self.module.Rules(Fraction(4, 5), audit.classify, audit.share, audit.proportion)
        self.totals = dict(zip(("file_rows", "at_risk", "qualifying", "clean"), totals), ambiguous=0)
        self.text, self.hidden, self.shown, self.empty = {}, {}, {}, set()
        for cells in self.shape.tables(*totals, free_exits):
            evaluation = self.module.evaluate(self.model(cells))
            table = tuple(cells[cell] for cell in self.shape.cells)
            self.text[table] = evaluation.text
            if evaluation.text not in self.shown:
                self.shown[evaluation.text] = self.shape.printed(evaluation.text)
                self.hidden[evaluation.text] = frozenset(self.shape.cells).difference(self.shown[evaluation.text])
                if "status" in json.loads(evaluation.text)["tier_2"]["earlier"]["relations"]:
                    self.empty.add(evaluation.text)
        self.same = collections.defaultdict(set)
        for table, text in self.text.items():
            self.same[text].add(table)
        by_hidden = {hidden: [tuple(move.get(cell, 0) for cell in self.shape.cells)
                              for move in self.shape.moves(hidden)] for hidden in set(self.hidden.values())}
        self.steps = {text: by_hidden[self.hidden[text]] for text in self.same}
        self.centres = {table for table in self.text if self.is_good(table)}
        # Step 12: a table without any breakdown left goes straight to step 13.
        self.accepted = {table for table in self.text if self.text[table] not in self.empty
                         and (table in self.centres or any(near in self.centres for near in self.adjacent(table)))}

    def model(self, cells):
        return self.module.model(self.totals, cells, self.rules)

    def adjacent(self, table):
        text = self.text[table]
        reached = (tuple(map(sum, zip(table, step))) for step in self.steps[text])
        return [other for other in reached if other in self.same[text]]

    def needed(self, table):
        hidden = self.hidden[self.text[table]]
        return [i for i, cell in enumerate(self.shape.cells) if cell in hidden and table[i]
                and not (self.shape.never_printed(cell) and table[i] >= self.minimum)]

    def is_good(self, table):
        around = self.adjacent(table)
        return all(any(other[i] != table[i] for other in around) for i in self.needed(table))

    def given_away(self, accepted):
        """Counts that a reader who runs the complete algorithm on every table can still pin down."""
        found = 0
        for text, tables in self.same.items():
            left = [table for table in tables if table in accepted]
            for i in {i for table in left for i in self.needed(table)}:
                found += len({table[i] for table in left}) < 2
        return found


TWO, THREE = ("CHGOFF", "PIF"), ("CHGOFF", "PIF", "EXEMPT")
CASES = {
    # name: statuses, revolvers, threshold, (file, at risk, qualifying, clean), free exits
    "one qualifying loan": (TWO, ("0",), 2, (3, 3, 1, 1), False),  # here "my own star" is not enough
    "three statuses": (THREE, ("0",), 2, (3, 3, 3, 0), False),
    "a coverage gap": (THREE, ("0",), 2, (3, 3, 2, 0), False),
    "two revolver groups": (TWO, ("0", "1"), 2, (3, 3, 3, 0), False),
    "reports left without a breakdown": (TWO, ("0",), 2, (1, 1, 1, 1), True),
}
if os.environ.get("SBA_STAR_ORACLE") == "full":  # some minutes
    CASES.update({
        "exits that match nothing": (TWO, ("0",), 2, (2, 2, 2, 0), True),
        "exits that match nothing, few qualify": (TWO, ("0",), 2, (2, 1, 1, 0), True),
        "exclusions and a clean change": (TWO, ("0",), 3, (5, 4, 3, 1), False),
        "a wider coverage gap": (TWO, ("0",), 3, (5, 5, 3, 0), False),
        "larger counts": (TWO, ("0",), 3, (7, 7, 7, 0), False),
        "larger counts and a clean change": (TWO, ("0",), 3, (6, 6, 6, 1), False),
    })


class OracleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.universes = {name: Universe(*case) for name, case in CASES.items()}

    @staticmethod
    def full_shape():
        order = PLAN["privacy"]["disclosure_control"]["order"]
        return Shape(tuple(order["LoanStatus"]), tuple(order["RevolverStatus"]), tuple(order["term"][1:]),
                     tuple(order["term"][1:4]), tuple(order["exit_gap"][:-1]))

    def test_the_program_lists_the_same_moves_as_the_plan_describes(self):
        full = self.full_shape()
        self.assertEqual(tuple(full.cells), program.CELLS)
        chance, never = random.Random(1), {cell for cell in full.cells if full.never_printed(cell)}
        for size in (4, 12, 30, 60, 84):
            hidden = frozenset(chance.sample(full.cells, size)) | never
            with self.subTest(size=size):
                self.assertEqual(program.moves(hidden), full.moves(hidden))

    def test_no_count_can_be_pinned_down_by_running_the_complete_algorithm(self):
        for name, universe in self.universes.items():
            with self.subTest(name):
                self.assertEqual(universe.given_away(universe.accepted), 0)
        self.assertGreater(sum(len(universe.accepted) for universe in self.universes.values()), 100)

    def test_no_text_prints_a_small_protected_count_or_a_wrong_one(self):
        for name, universe in self.universes.items():
            for table, text in universe.text.items():
                count = dict(zip(universe.shape.cells, table))
                for cell, value in universe.shown[text].items():
                    self.assertEqual(value, count[cell], (name, cell))
                    self.assertFalse(0 < value < universe.minimum, (name, cell))
                for table_name in universe.shape.groups:  # the cell that is never printed, where its row gives it away
                    for label in universe.shape.groups[table_name]:
                        row = [(table_name, label, term) for term in ("rows", *universe.shape.terms[:-1])]
                        if all(cell in universe.shown[text] for cell in row):
                            rest = count[row[0]] - sum(count[cell] for cell in row[1:])
                            self.assertFalse(0 < rest < universe.minimum, (name, table_name, label))

    def test_steps_one_to_five_withhold_what_the_plan_says(self):
        full, chance = self.full_shape(), random.Random(8)
        rules = program.Rules(Fraction(4, 5), audit.classify, audit.share, audit.proportion)
        for case in range(250):
            totals, count = random_counts(full, chance, small=case % 2 == 0)
            report = program.model(totals, count, rules)
            with self.subTest(case=case):
                self.assertEqual(program.complement(report, program.primary(report)), full.five_steps(count, 10))
        for name, universe in self.universes.items():
            for table, text in universe.text.items():
                needed = universe.shape.five_steps(dict(zip(universe.shape.cells, table)), universe.minimum)
                self.assertLessEqual(needed, universe.hidden[text], name)

    def test_the_program_calls_exactly_the_listed_tables_feasible(self):
        chance = random.Random(4)
        for name, universe in self.universes.items():
            tables, relations = sorted(universe.text), universe.module.relations
            for _ in range(1500):
                table = chance.choice(tables)
                other = list(chance.choice(tables) if chance.random() < 0.3 else table)
                for _ in range(chance.randint(0, 3)):
                    other[chance.randrange(len(other))] += chance.choice((-1, 1))
                one, two = (dict(zip(universe.shape.cells, cells)) for cells in (table, other))
                found = universe.module.feasible(universe.model(one), two, {})
                if min(other) < 0:
                    self.assertFalse(found)
                    continue
                told = lambda cells: (relations(cells), universe.module.indicator(universe.model(cells), cells))
                if told(one) == told(two):
                    self.assertEqual(found, tuple(other) in universe.text, name)

    def test_tables_without_a_breakdown_are_never_accepted(self):
        universe = self.universes["reports left without a breakdown"]
        self.assertTrue(universe.empty)
        for text in universe.empty:
            told = {str(universe.module.relations(dict(zip(universe.shape.cells, table))))
                    for table in universe.same[text]}
            if len(told) > 1:  # one text, different relations: the case the proof must not meet
                break
        else:
            self.fail("this universe no longer shows the case")
        self.assertFalse({table for table in universe.accepted if universe.text[table] in universe.empty})

    def test_every_accepted_table_has_the_second_tables_the_proof_promises(self):
        for name, universe in self.universes.items():
            for table in universe.accepted:
                centre = next(near for near in [table, *universe.adjacent(table)] if near in universe.centres)
                star = [centre, *universe.adjacent(centre)]
                self.assertIn(table, star)
                self.assertLessEqual(set(star), universe.accepted)
                self.assertEqual({universe.text[other] for other in star}, {universe.text[table]})
                for i in universe.needed(table):
                    self.assertGreater(len({other[i] for other in star}), 1, name)

    def test_the_program_accepts_exactly_the_tables_the_oracle_accepts(self):
        chance = random.Random(2)
        for name, universe in self.universes.items():
            tables = sorted(universe.text)
            for table in chance.sample(tables, min(25, len(tables))):
                decisions = universe.module.decide(universe.model(dict(zip(universe.shape.cells, table))))
                with self.subTest(name, table=table):
                    fell_back = set(decisions.unprotected) == set(universe.module.BLOCKS)
                    self.assertEqual(not fell_back, table in universe.accepted)

    def test_neighbourhoods_and_centres_do_differ_so_the_weaker_arguments_fail(self):
        """The proof must not lean on equal neighbourhoods or on every neighbour being a good centre."""
        pairs = [(universe, table, other) for universe in self.universes.values() for table in universe.centres
                 for other in universe.adjacent(table)]
        steps = lambda universe, table: {tuple(b - a for a, b in zip(table, near)) for near in universe.adjacent(table)}
        self.assertTrue(any(steps(u, a) != steps(u, b) for u, a, b in pairs[:200]))
        self.assertTrue(any(other not in universe.centres for universe, _, other in pairs))
        self.assertTrue(all(table in universe.adjacent(other) for universe, table, other in pairs))

    def test_the_oracle_notices_rules_that_are_too_weak(self):
        self.assertGreater(sum(u.given_away(set(u.text)) for u in self.universes.values()), 0)  # steps 1 to 11 alone
        self.assertGreater(self.universes["one qualifying loan"].given_away(
            self.universes["one qualifying loan"].centres), 0)  # own star only


if __name__ == "__main__":
    unittest.main()
