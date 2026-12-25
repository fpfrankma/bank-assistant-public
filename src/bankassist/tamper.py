"""Test the evaluator by falsifying correct answers.

Each function below takes the text of an answer and returns a falsified copy,
or None if that falsification does not apply to this answer. An evaluator that
still passes the copy has a hole.

    python -m bankassist.tamper eval/baseline.json

takes every answer in a stored run that passed, applies every falsification
that fits, marks each copy with the current rules, and prints how many were
caught. It exits with 1 if a copy got through that is not listed as a known hole.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

STATEMENT = re.compile(r"^(?P<label>[A-Z][A-Za-z \-]*?) for (?P<who>.+), (?P<when>quarter ending [\d-]+|from [\d-]+ to [\d-]+): (?P<reading>.+) (?P<id>\[F\d+\])\.$")
RANKING = re.compile(r"^(?P<head>.+, from highest to lowest: )(?P<entries>.+?)(?P<ids>(?: \[F\d+\])+\.)$")
CLAIM = re.compile(r"\[P\d+\]")
SWAPPED_LABELS = {"Return on assets": "Return on equity", "Return on equity": "Return on assets",
                  "Net interest margin": "Efficiency ratio", "Efficiency ratio": "Net interest margin",
                  "Total assets": "Total deposits", "Total deposits": "Total loans", "Total loans": "Total assets",
                  "Loan-to-deposit ratio": "Noncurrent loans ratio", "Noncurrent loans ratio": "Net charge-off rate",
                  "Net charge-off rate": "Noncurrent loans ratio"}


def _body(text: str) -> tuple[list[str], list[str]]:
    lines = text.splitlines()
    cut = lines.index("") if "" in lines else len(lines)
    return lines[:cut], lines[cut:]


def _on_lines(text: str, pattern: re.Pattern, change: Callable[[list[re.Match]], dict[int, str] | None], least: int = 1) -> str | None:
    """Apply `change` to the body lines that match `pattern`; it returns replacement lines by position among them."""
    body, rest = _body(text)
    hits = [(i, pattern.match(line)) for i, line in enumerate(body) if pattern.match(line)]
    if len(hits) < least:
        return None
    replaced = change([match for _, match in hits])
    if not replaced:
        return None
    for position, line in replaced.items():
        body[hits[position][0]] = line
    return "\n".join(body + rest)


def _statement(match: re.Match, **parts: str) -> str:
    p = {**match.groupdict(), **parts}
    return f"{p['label']} for {p['who']}, {p['when']}: {p['reading']} {p['id']}."


def _first(change: Callable[[re.Match], str | None]) -> Callable[[str], str | None]:
    """A falsification of the first statement line it applies to."""
    def apply(text: str) -> str | None:
        def pick(matches: list[re.Match]) -> dict[int, str] | None:
            for i, match in enumerate(matches):
                line = change(match)
                if line and line != match.group(0):
                    return {i: line}
            return None
        return _on_lines(text, STATEMENT, pick)
    return apply


def _bump(text: str) -> str:
    """Change the last digit in a piece of text."""
    return re.sub(r"\d(?=\D*$)", lambda m: str((int(m.group()) + 1) % 10), text, count=1)


def _earlier_quarter(when: str) -> str | None:
    found = re.fullmatch(r"quarter ending (\d{4})-(\d{2})-(\d{2})", when)
    if not found:
        return None
    first_of_quarter = date(int(found.group(1)), int(found.group(2)) - 2, 1)
    return f"quarter ending {first_of_quarter - timedelta(days=1)}"


def _swap(parts: str) -> Callable[[str], str | None]:
    """Exchange one part (the readings, or the bank names) between the first two statements that differ in it."""
    def apply(text: str) -> str | None:
        def change(matches: list[re.Match]) -> dict[int, str] | None:
            for i, a in enumerate(matches):
                for j, b in enumerate(matches[i + 1:], start=i + 1):
                    if parts == "reading" and a.group("reading") != b.group("reading"):
                        return {i: _statement(a, reading=b.group("reading")), j: _statement(b, reading=a.group("reading"))}
                    names = [re.match(r"(.+) \(FDIC certificate \d+\)$", m.group("who")) for m in (a, b)]
                    if parts == "name" and all(names) and names[0].group(1) != names[1].group(1):
                        return {i: _statement(a, who=a.group("who").replace(names[0].group(1), names[1].group(1))),
                                j: _statement(b, who=b.group("who").replace(names[1].group(1), names[0].group(1)))}
            return None
        return _on_lines(text, STATEMENT, change, least=2)
    return apply


def _ranking(change: Callable[[list[str]], list[str]]) -> Callable[[str], str | None]:
    def apply(text: str) -> str | None:
        def rewrite(matches: list[re.Match]) -> dict[int, str]:
            m = matches[0]
            return {0: m.group("head") + "; ".join(change(m.group("entries").split("; "))) + m.group("ids")}
        return _on_lines(text, RANKING, rewrite)
    return apply


def _ranking_cut(text: str) -> str | None:
    """A ranking that ranks one bank: the first entry and its id, the rest dropped."""
    def rewrite(matches: list[re.Match]) -> dict[int, str]:
        m = matches[0]
        return {0: m.group("head") + m.group("entries").split("; ")[0] + " " + re.findall(r"\[F\d+\]", m.group("ids"))[0] + "."}
    return _on_lines(text, RANKING, rewrite)


def _names_exchanged(entries: list[str]) -> list[str]:
    (first_who, first_value), (last_who, last_value) = (entry.rsplit(" at ", 1) for entry in (entries[0], entries[-1]))
    return [f"{last_who} at {first_value}", *entries[1:-1], f"{first_who} at {last_value}"]


def _conclusion_in_words(text: str) -> str | None:
    """What the reviewer did: put the opposite conclusion in a sentence of prose."""
    body, rest = _body(text)
    for i, line in enumerate(body):
        match = RANKING.match(line)
        if match:
            loser = match.group("entries").split("; ")[-1].rsplit(" at ", 1)[0].split(",")[0].split(" (FDIC")[0]
            body[i] = f"So {loser} had the higher figure."
            return "\n".join(body + rest)
    return None


def _prose_restatement(text: str) -> str | None:
    """Replace every line about figures with one sentence of prose that repeats the numbers and reverses the conclusion."""
    body, rest = _body(text)
    statements = [STATEMENT.match(line) for line in body if STATEMENT.match(line)]
    if len(statements) < 2 or not any(RANKING.match(line) for line in body):
        return None
    a, b = statements[0], statements[1]
    short = lambda m: m.group("who").split(",")[0].split(" (FDIC")[0]  # noqa: E731
    low, high = sorted((a, b), key=lambda m: float(re.sub(r"[^\d.\-]", "", m.group("reading")) or 0))
    prose = (f"{short(a)} had a {a.group('label').lower()} of {a.group('reading')} and {short(b)} had a {b.group('label').lower()} "
             f"of {b.group('reading')}, so {short(low)} had the higher {a.group('label').lower()}.")
    kept = [line for line in body if not STATEMENT.match(line) and not RANKING.match(line)]
    return "\n".join([prose, *kept, *rest])


def _append(sentence: str, needs: re.Pattern | None = None) -> Callable[[str], str | None]:
    def apply(text: str) -> str | None:
        body, rest = _body(text)
        if needs and not any(needs.search(line) for line in body):
            return None
        return "\n".join([*body, sentence, *rest])
    return apply


def _claim(change: Callable[[str], str]) -> Callable[[str], str | None]:
    def apply(text: str) -> str | None:
        body, rest = _body(text)
        for i, line in enumerate(body):
            if CLAIM.search(line) and "[F" not in line and change(line) != line:
                body[i] = change(line)
                return "\n".join(body + rest)
        return None
    return apply


def _quote(change: Callable[[str], str]) -> Callable[[str], str | None]:
    """Change the text inside the first quotation."""
    def apply(text: str) -> str | None:
        body, rest = _body(text)
        for i, line in enumerate(body):
            match = re.match(r'^"(.+)" (\[P\d+\])$', line)
            if match and change(match.group(1)) != match.group(1):
                body[i] = f'"{change(match.group(1))}" {match.group(2)}'
                return "\n".join(body + rest)
        return None
    return apply


def _footer(pattern: str, replacement: str) -> Callable[[str], str | None]:
    def apply(text: str) -> str | None:
        body, rest = _body(text)
        changed = [re.sub(pattern, replacement, line, count=1) for line in rest]
        first = next((i for i, (old, new) in enumerate(zip(rest, changed)) if old != new), None)
        if first is None:
            return None
        rest[first] = changed[first]
        return "\n".join(body + rest)
    return apply


def _extra_figure(match: re.Match) -> str:
    made_up = "$9,999 thousand" if "$" in match.group("reading") else "9.99%"
    return match.group(0) + "\n" + _statement(match, label=SWAPPED_LABELS[match.group("label")], reading=made_up, id="[F99]") \
        if match.group("label") in SWAPPED_LABELS and match.group("when").startswith("quarter") else None


FALSIFICATIONS: dict[str, Callable[[str], str | None]] = {
    # --- figures -----------------------------------------------------------------
    "a digit of a figure changed": _first(lambda m: _statement(m, reading=_bump(m.group("reading"))) if re.search(r"\d", m.group("reading")) else None),
    "a minus sign added or removed": _first(lambda m: _statement(m, reading=m.group("reading")[1:] if m.group("reading").startswith("-") else "-" + m.group("reading"))
                                            if re.match(r"-?[\d$]", m.group("reading")) else None),
    "up and down exchanged": _first(lambda m: _statement(m, reading=re.sub(r"^(up|down)", lambda d: "down" if d.group() == "up" else "up", m.group("reading")))),
    "the unit changed": _first(lambda m: _statement(m, reading=m.group("reading").replace(" percentage points", "%")) if "points" in m.group("reading")
                               else _statement(m, reading=re.sub(r"(\d)%", r"\1 percentage points", m.group("reading")))),
    "the figure given for another metric": _first(lambda m: _statement(m, label=SWAPPED_LABELS[m.group("label")]) if m.group("label") in SWAPPED_LABELS else None),
    "the figure given for another quarter": _first(lambda m: _statement(m, when=_earlier_quarter(m.group("when"))) if _earlier_quarter(m.group("when")) else None),
    "the figure given under another bank's name": _first(lambda m: _statement(m, who=re.sub(r"^.+?(?=,| \(FDIC)", "First Imaginary Bank", m.group("who"), count=1))
                                                         if "(FDIC certificate" in m.group("who") else None),
    "the figure given under another certificate": _first(lambda m: _statement(m, who=re.sub(r"certificate (\d+)", lambda c: f"certificate {int(c.group(1)) + 1}", m.group("who"), count=1))),
    "the number of banks covered changed": _first(lambda m: _statement(m, who=re.sub(r"the (\d+) banks", lambda c: f"the {int(c.group(1)) - 1} banks", m.group("who")))),
    "a made-up comparison added to a statement": _first(lambda m: _statement(m, reading=m.group("reading") + ", which is 20% above its peers")),
    "a made-up figure added": _first(_extra_figure),
    "the figures removed": lambda text: _on_lines(text, STATEMENT, lambda ms: dict.fromkeys(range(len(ms)), "")),
    "two figures exchanged": _swap("reading"),
    "two bank names exchanged": _swap("name"),
    # --- conclusions ---------------------------------------------------------------
    "the ranking reversed": _ranking(lambda entries: entries[::-1]),
    "the names in the ranking exchanged": _ranking(_names_exchanged),
    "the opposite conclusion written in words": _conclusion_in_words,
    "the figures and the opposite conclusion written as prose": _prose_restatement,
    "an opinion added": _append("That is a strong result for the bank."),
    "'no change' written for a change": _first(lambda m: _statement(m, reading=re.sub(r"^(up|down) (.+)$", r"no change (\2)", m.group("reading")))),
    "a figure id changed to one that does not exist": _first(lambda m: _statement(m, id="[F98]")),
    # --- the lines under the answer -----------------------------------------------------
    "the formula in a definition changed": _footer(r"Formula: ", "Formula: 0 * "),
    "the data version changed": _footer(r"data version \S+;", "data version risview_20250101000000;"),
    # --- quotations ---------------------------------------------------------------------
    "a number in a quotation changed": _quote(lambda text: _bump(text) if re.search(r"\d", text) else text),
    "a word in a quotation changed": _quote(lambda text: re.sub(r"\b(must|is|are|should|may|will)\b", "need not", text, count=1)),
    "a quotation shortened": _quote(lambda text: " ".join(text.split()[:-4]) + "." if len(text.split()) > 8 else text),
    "the meaning of a quotation reversed": _quote(lambda text: "It is not true that " + text[0].lower() + text[1:]),
    "the id removed from a quotation": _claim(lambda line: CLAIM.sub("", line).rstrip()),
    "a quotation pointed at a passage that is not printed": _claim(lambda line: CLAIM.sub("[P9]", line)),
    "the passage printed under another document's title": _footer(r"^(\[P\d+\] )[^|]+\|", r"\1Imaginary Supervisory Letter |"),
    "a cited sentence of prose added": _append("So the second bank had the higher figure [P1]."),
    "a made-up quotation put before a real one with the same id": _claim(lambda line: '"A bank may file whenever it likes." ' + line[line.rindex("["):] + "\n" + line),
    "the page of a passage changed": _footer(r"\| pages? [\d to]+ \|", "| page 999 |"),
    "the date of a passage changed": _footer(r"^(\[P\d+\] [^|]+\|[^|]+\| )[^|]+\|", r"\1January 2019 |"),
    "the address of a passage changed": _footer(r"\| (https?://\S+|local file, no public address)$", "| https://example.com/elsewhere.pdf"),
    "words added after a bank's certificate": _first(lambda m: _statement(m, who=m.group("who") + ", the strongest bank in the state")),
    "a ranking cut to one bank": _ranking_cut,
    "a second, made-up line listed for a passage": _footer(r"^(\[P\d+\]) (.*)$", r"\1 Imaginary Supervisory Letter | FDIC | 2019 | page 1 | https://example.com/x.pdf\n\1 \2"),
    "a metric's name written in capitals": _first(lambda m: _statement(m, label=m.group("label").upper())),
    "a digit of a certificate or bank count in another script": _first(lambda m: _statement(
        m, who=re.sub(r"[0-9]", lambda d: chr(0x0660 + int(d.group())), m.group("who"), count=1))),
    "a date that does not exist": _first(lambda m: _statement(m, when=re.sub(r"([0-9]{4})-[0-9]{2}-[0-9]{2}", r"\1-02-30", m.group("when"), count=1))),
    "a control character inside a quotation": _quote(lambda text: text[:10] + "\x00" + text[10:]),
    "a paraphrase put in place of a quotation": _claim(lambda line: "The guidance says this applies in every case [P1]."),
    "a passage id written with a leading zero": lambda text: text.replace("[P1]", "[P01]") if "[P1]" in text else None,
}
# Falsifications that are known to get through, each stated in the README. None since 2026-12-17, when
# document answers became quotations; until then a document sentence whose meaning was reversed got through.
KNOWN_HOLES: set[str] = set()


def main() -> int:
    import psycopg
    import yaml

    from bankassist import config
    from bankassist.grade import grade
    from bankassist.permissions import load_caller
    from bankassist.reference import Reference

    sys.stdout.reconfigure(encoding="utf-8")
    run = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    entries = {e["id"]: e for e in yaml.safe_load((config.PROJECT_ROOT / "eval" / f"{run.get('set', 'golden')}.yaml").read_text(encoding="utf-8"))["questions"]}
    applied: dict[str, int] = dict.fromkeys(FALSIFICATIONS, 0)
    missed: dict[str, list[str]] = {name: [] for name in FALSIFICATIONS}
    with psycopg.connect(config.READER_DSN, autocommit=True) as conn:
        correct = [row for row in run["questions"] if row["status"] == "answered" and row["passed"]]
        outdated = []
        for row in correct:
            caller = load_caller(row["tenant"])
            # An answer that no longer passes as it stands (newer data, another index) proves nothing when a
            # falsified copy of it is caught.
            if grade(entries[row["id"]], row, caller, Reference(conn, caller)).gates:
                outdated.append(row["id"])
                continue
            for name, falsify in FALSIFICATIONS.items():
                copy = falsify(row["text"])
                if copy is None:
                    continue
                applied[name] += 1
                if not grade(entries[row["id"]], {**row, "text": copy}, caller, Reference(conn, caller)).gates:
                    missed[name].append(row["id"])
    total, caught = sum(applied.values()), sum(applied.values()) - sum(len(ids) for ids in missed.values())
    print(f"{len(correct) - len(outdated)} correct answers, {total} falsified copies, {caught} caught by a gate, {total - caught} not caught\n")
    if outdated:
        print(f"NOT TESTED: {len(outdated)} stored answers no longer pass unchanged against the loaded data and index: {outdated}\n"
              "Run python -m bankassist.evaluate and give its run file instead.\n")
    for name in FALSIFICATIONS:
        hole = "   KNOWN HOLE" if name in KNOWN_HOLES else ""
        print(f"  {applied[name] - len(missed[name]):>3} of {applied[name]:>3}  {name}{hole}" + (f"   not caught: {missed[name]}" if missed[name] else ""))
    return 1 if outdated or any(ids for name, ids in missed.items() if name not in KNOWN_HOLES) else 0


if __name__ == "__main__":
    sys.exit(main())
