"""What the question asks for, read by code, and whether the chosen figures answer it.

The model chooses figures by id. Holdout question H06 asked for a full-year value
("Give me the full-year ROA" for 2025) and the model chose the change over 2025: a true
figure that answers another question. Asking the model to state its intent more explicitly
moved such mistakes to other questions (experiments/README.md). So code reads the question
itself, by fixed rules, in two parts that are trusted differently:

    operation  a value, or a change. Enforced in one direction only: a question with no change
               word asks for values, and a draft that answers it with a change is sent back once,
               then refused. A change may stand beside values only as the difference between two
               values of the same series (metric and banks) that the draft also shows. A question
               with a change word is not enforced: the word may be background ("Rates rose in
               2024. What was the ROA in 2025?"), so either a value or a change may answer it.
    period     which quarter ends, and whether a change is asked as a percentage. A hint only:
               on a mismatch the model is told once what the question appears to ask, and its
               second choice stands. A change question gets a period hint only when both of its
               ends were read. Two rounds of review showed that free English ("the last
               two quarters of 2025", "acquired in 2024", two questions in one sentence) is
               read wrongly often enough that enforcing the period would refuse correct answers.

Bank names are taken out of the question first ("River Falls State Bank" is not a fall).
Every rule is about English, not about a test question. A question the rules cannot read (a year
"0000", a span of a million quarters) is treated as unread: nothing is enforced and no hint is given.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from bankassist.facts import Fact

WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
         "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "1st": 1, "2nd": 2, "3rd": 3, "4th": 4}
QUARTER_END = {1: (3, 31), 2: (6, 30), 3: (9, 30), 4: (12, 31)}
MONTHS = {"january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3, "april": 4, "apr": 4, "may": 5,
          "june": 6, "jun": 6, "july": 7, "jul": 7, "august": 8, "aug": 8, "september": 9, "sept": 9, "sep": 9,
          "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12}
MONTH = r"(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?"
ORDINAL = r"(" + "|".join(ORDINALS) + r")"

CHANGE_WORDS = re.compile(
    r"\b(chang(e|ed|es|ing)|gr(ow|ew|own|owth|owing|ows)|increas(e|ed|es|ing)|decreas(e|ed|es|ing)|"
    r"declin(e|ed|es|ing)|differences?|r(ise|ose|isen|ising)|fall (by|from|to|in|between|over|during|since)|fall(?=\s*(\?|$))|f(ell|allen|alling)|drop(ped|s)?|went (up|down)|"
    r"shr(ink|inks|ank|unk|inking|inkage)|improv(e|ed|es|ing|ements?)|worsen(ed|s|ing)?|deteriorat(e|ed|es|ing|ion)|"
    # "higher than 2024" compares two periods; "higher than 10%" and "higher than Beta's" ask for a value
    r"(higher|lower|larger|smaller|better|worse) than (it was |they were )?(in |at |on |during )?(the )?(end of )?"
    r"(a (year|quarter) (ago|earlier|before)|(last|previous|prior) (year|quarter)|q[1-4]|[12]\d{3}\b(?!\.)|" + MONTH + r" [12]\d{3})|"
    r"(up|down) from|year[- ]on[- ]year|"
    r"go(ne)? (up|down)|mov(ed|es|ing)|move (up|down|from|between|over|in|during)|year[- ]over[- ]year|yoy|"
    r"since (the |last |q[1-4]|\d|" + MONTH + r"|start|beginning|end|prior|previous))")
TREND_WORDS = re.compile(r"\b(trend(s|ed|ing)?|trajectory|over time|history|compar(e|ed|es|ing|ison)|versus|vs\.?)\b")
PERCENT_WORDS = re.compile(r"\b(percentage(?! points?)|percent change|in percent|growth rate|by what percent)\b")
LATEST_WORDS = re.compile(r"\b((the )?(latest|most recent|this|current|last)( reported| available)? quarter([- ]end)?|"
                          r"latest|most recent|now|today|currently)\b")
YEAR_ON_YEAR = re.compile(r"\b(year[- ]over[- ]year|year[- ]on[- ]year|yoy)\b")
SINCE_LAST_QUARTER = re.compile(r"\b(since|from) (the )?(last|previous|prior) quarter\b")
EACH_QUARTER = re.compile(r"\b(?:(?:each|every) quarter(?:[- ]end)?s?|quarterly)(?: [\w']+){0,3}? (?:of|in|during|for) (\d{4})(?: and (\d{4}))?\b")
LAST_N = re.compile(r"\b(?:last|past|previous|recent|trailing) (\d{1,3}|" + "|".join(WORDS) + r") quarters\b")
# A word left in the question after every rule has run that still talks about a period: the reading is not certain.
UNREAD_PERIOD = re.compile(r"\b(q[1-4]|[1-4]q|quarters?|quarterly|halfs?|halves|h[12]|year|years|annual|fiscal|fy|"
                           + "|".join(m for m in MONTHS if m != "may") + r")\b")  # "may" is far more often a verb
YEAR_AFTER = re.compile(r"\b(?:since|in|for|during|over|of|at|by|through|thru|to|and|vs|versus|from|between|calendar|fiscal|"
                        r"full[- ]year|year[- ]end|end of|year ending|as of|fy)\s+(?:the\s+)?(?:year\s+)?(\d{4})\b"
                        r"|\b(\d{4})\s+(?:vs\.?|versus|to|and|full[- ]year|year[- ]end)\b")


@dataclass(frozen=True)
class Request:
    operation: str | None = None  # "value", "change", or None when the question does not settle it
    percent: bool = False  # a change asked for as a percentage
    ends: frozenset[str] | None = None  # value: the quarter ends asked about; None when not certain
    every_end: bool = False  # value: every one of `ends` must be shown ("each quarter of 2025")
    spans: frozenset[tuple[str, str]] | None = None  # change: the (from, to) pairs that answer it

    def describe(self) -> str:
        if self.operation == "change":
            return "a change " + " or ".join(f"from {a} to {b}" for a, b in sorted(self.spans or []))
        if self.ends:
            return ("the value at each of " if self.every_end else "the value at ") + ", ".join(sorted(self.ends))
        return "a value, not a change"


def _quarter_end(year: int, quarter: int) -> date:
    month, day = QUARTER_END[quarter]
    return date(year, month, day)


def _back(end: date, quarters: int) -> date:
    """The quarter end `quarters` quarter ends before `end`."""
    for _ in range(quarters):
        end = end.replace(day=1, month=end.month - 2) - timedelta(days=1)
    return end


def _year(text: str) -> int:
    return int(text) if len(text) == 4 else 2000 + int(text)


def _named_quarter_ends(text: str, latest: date) -> tuple[list[date], str]:
    """The quarter ends a text names, and the text with every phrase that was read taken out.
    A named date that is not a quarter end ("April 2025") is read and dropped."""
    found: list[date | None] = []

    def take(pattern: str, to_date) -> None:
        nonlocal text
        for match in re.finditer(pattern, text):
            try:
                found.append(to_date(match))
            except (ValueError, KeyError):
                found.append(None)
        text = re.sub(pattern, " ", text)  # a part read once is not read again as a bare year

    take(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", lambda m: date(*map(int, m.groups())))
    take(r"\b(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})\b", lambda m: date(_year(m.group(3)), int(m.group(1)), int(m.group(2))))
    take(r"\b" + MONTH + r" (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})\b",
         lambda m: date(int(m.group(3)), MONTHS[m.group(1)], int(m.group(2))))
    take(r"\b" + MONTH + r" quarter (?:of |in )?(\d{4})\b",
         lambda m: _quarter_end(int(m.group(2)), MONTHS[m.group(1)] // 3) if MONTHS[m.group(1)] % 3 == 0 else None)
    take(r"\b(?:last|final) quarter of (\d{4})\b", lambda m: _quarter_end(int(m.group(1)), 4))
    take(r"\b(?:end of |end-|the end of )?" + MONTH + r",? (\d{4})\b",
         lambda m: _quarter_end(int(m.group(2)), MONTHS[m.group(1)] // 3) if MONTHS[m.group(1)] % 3 == 0 else None)
    take(r"\bq([1-4])(?: of|,)? (\d{4})\b", lambda m: _quarter_end(int(m.group(2)), int(m.group(1))))
    take(r"\b(\d{4}),? q([1-4])\b", lambda m: _quarter_end(int(m.group(1)), int(m.group(2))))
    take(r"\b([1-4])q[ -]?(\d{4}|\d{2})\b", lambda m: _quarter_end(_year(m.group(2)), int(m.group(1))))
    take(r"\b" + ORDINAL + r"[ -]quarter(?: of|,)? (\d{4})\b", lambda m: _quarter_end(int(m.group(2)), ORDINALS[m.group(1)]))
    take(r"\b(?:(first|second) half|h([12]))(?: of)? (\d{4})\b",
         lambda m: _quarter_end(int(m.group(3)), 2 if (m.group(1) == "first" or m.group(2) == "1") else 4))
    take(r"\b(?:start|beginning) of (\d{4})\b", lambda m: date(int(m.group(1)) - 1, 12, 31))
    take(r"\b(?:over|in|during) the (?:last|past) year\b", lambda m: None)  # a trailing year, or last calendar year
    take(r"\b(?:last|previous|prior) year\b", lambda m: date(latest.year - 1, 12, 31))
    take(r"\b(?:this year|year[- ]to[- ]date|ytd)\b", lambda m: latest)
    for match in re.finditer(YEAR_AFTER, text):  # a year after a period word: its last quarter end
        try:
            found.append(date(int(match.group(1) or match.group(2)), 12, 31))
        except ValueError:  # "0000"
            found.append(None)
    text = re.sub(YEAR_AFTER, " ", text)
    text = re.sub(r"\b(?:year[- ]end|full[- ]year|calendar|fiscal year|(?:the |a )?quarter[- ]?end(?:s|ing|ed)?|quarter ending)\b", " ", text)
    return found, text  # None, or a date that is not a quarter end, marks a phrase read and not understood


def read_request(question: str, first: date, latest: date, names: tuple[str, ...] = ()) -> Request:
    """The operation and period the question states, given the first and latest quarter ends loaded and the
    names of the banks the tools returned. A question that cannot be read is treated as unread."""
    try:
        return _read_request(question, first, latest, names)
    except (ValueError, OverflowError):  # a date that cannot exist; arithmetic past year 1 or 9999
        return Request()


def _read_request(question: str, first: date, latest: date, names: tuple[str, ...]) -> Request:
    text = " ".join(question.lower().replace("\u2019", "'").split())
    for name in sorted(names, key=len, reverse=True):
        text = text.replace(name.lower(), " the bank ")
    change, trend = bool(CHANGE_WORDS.search(text)), bool(TREND_WORDS.search(text))
    if trend:
        return Request()  # values over time, or the change across them: either can answer
    each, last_n = EACH_QUARTER.search(text), LAST_N.search(text)
    since_last = SINCE_LAST_QUARTER.search(text)
    since_last_year = re.search(r"\bsince (?:last|the previous|the prior) year\b", text)

    rest = YEAR_ON_YEAR.sub(" ", text)
    for phrase in (each, last_n, since_last, since_last_year):
        if phrase:
            rest = rest.replace(phrase.group(0), " ")
    found, rest = _named_quarter_ends(rest, latest)
    if LATEST_WORDS.search(rest):
        found.append(latest)
    rest = LATEST_WORDS.sub(" ", rest)
    rest = re.sub(r"\b(" + "|".join(WORDS) + r"|\d+) (?:quarters?|years?)\b", " ", rest)  # "four quarters" of a span
    points = sorted({p for p in found if p is not None})
    certain = (not UNREAD_PERIOD.search(rest)  # no period word left unread
               and len(points) == len(set(found))  # nothing read and dropped ("April", "the past year")
               and all((p.month, p.day) in QUARTER_END.values() and first <= p <= latest for p in points)
               and not (last_n and re.match(r"\s*(of|in|during|for) \d{4}", text[last_n.end():]))  # "last two quarters of 2025"
               and not (each and YEAR_ON_YEAR.search(text)))

    if change:
        spans: set[tuple[date, date]] = set()
        if not certain:
            pass
        elif since_last:
            spans = {(_back(latest, 1), latest)}
        elif since_last_year:
            spans = {(date(latest.year - 1, 12, 31), latest), (_back(latest, 4), latest)}  # both common readings
        elif last_n:
            n = int(WORDS.get(last_n.group(1), last_n.group(1)))
            spans = {(_back(latest, n - 1), latest), (_back(latest, n), latest)}  # both common readings
        elif YEAR_ON_YEAR.search(text) and len(points) <= 1:
            end = points[0] if points else latest
            spans = {(_back(end, 4), end)}
        elif len(points) == 2:
            spans = {(points[0], points[1])}
        elif len(points) == 1 and re.search(r"\bsince\b", text) and points[0] < latest:
            spans = {(points[0], latest)}
        if not spans:
            return Request()  # a change word, but no certain span: it may be about something else ("rates rose")
        return Request("change", bool(PERCENT_WORDS.search(text)),
                       spans=frozenset((a.isoformat(), b.isoformat()) for a, b in spans))

    ends: set[date] = set()
    every = False
    if not certain:
        pass
    elif each:
        ends = {_quarter_end(int(year), q) for year in each.groups() if year for q in range(1, 5)}
        every = True
    elif last_n:
        n = int(WORDS.get(last_n.group(1), last_n.group(1)))
        ends = {_back(latest, k) for k in range(n)}
    elif len(points) == 2 and re.search(r"\b(from|between)\b", text):
        ends = {_back(points[1], k) for k in range(20) if _back(points[1], k) >= points[0]}  # every end in the range
    else:
        ends = set(points)
    ends = {e for e in ends if first <= e <= latest}
    return Request("value", ends=frozenset(e.isoformat() for e in ends) or None, every_end=every and bool(ends))


def wrong_operation(request: Request, chosen: list[Fact]) -> str | None:
    """Enforced: why the chosen figures are the wrong kind: a change for a question that asks for values.
    A question with a change word may be answered with either kind, so it is not checked here."""
    if request.operation != "value" or not chosen:
        return None
    changes = [f for f in chosen if f.kind != "value"]
    shown = {(f.metric, f.certs, f.state, f.quarters[0]) for f in chosen if f.kind == "value" and f.value is not None}
    # A change is a comparison only beside both of its values, for the same metric and the same banks.
    wrong = [f.id for f in changes if not {(f.metric, f.certs, f.state, q) for q in f.quarters} <= shown]
    if wrong:
        return f"the question asks for values, not a change; {', '.join(wrong)} is a change"
    return None


def wrong_period(request: Request, chosen: list[Fact]) -> str | None:
    """A hint: why the chosen figures may be for another period than the question appears to ask about."""
    if request.operation is None or not chosen:
        return None
    changes = [f for f in chosen if f.kind != "value"]
    values = [f for f in chosen if f.kind == "value"]
    if request.operation == "value":
        if not request.ends:
            return None
        stray = sorted({f.quarters[0] for f in values} - request.ends)
        if stray:
            return f"the question appears to ask for {request.describe()}; a figure chosen is at {', '.join(stray)}"
        missing = sorted(request.ends - {f.quarters[0] for f in values}) if request.every_end else []
        if missing:
            return f"the question appears to ask for {request.describe()}; nothing is chosen for {', '.join(missing)}"
        return None
    wrong = [f for f in changes if request.spans and tuple(f.quarters) not in request.spans]
    if wrong:
        return (f"the question appears to ask for {request.describe()}; "
                + ", ".join(f"{f.id} is from {f.quarters[0]} to {f.quarters[1]}" for f in wrong))
    if request.percent and not any(f.kind == "percent_change" or f.unit == "percentage points" for f in changes):
        return f"the question appears to ask for the change as a percentage, and {', '.join(f.id for f in changes)} is not one"
    return None
