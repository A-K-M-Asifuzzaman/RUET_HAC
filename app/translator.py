"""Deterministic spoken-rule compiler (Rule Language §1.7 and §2).

Rule text is untrusted data. It is only matched by fixed regular expressions and
grounded against a closed keyword registry; nothing in it is ever executed.
Pipeline: mask quoted literals -> extract outcome words -> isolate the condition
-> protect lists/enumerations -> recursive-descent grouping -> ground each leaf.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import re
import unicodedata

from .compiler import CompilationError, supplied_default
from .models import (
    All, AnyOf, Compare, CompiledRuleset, Condition, Not, Outcome, Rule, SpokenRuleset, Value,
)

COMPILER_VERSION = "p06.5"
OPEN, CLOSE = "⟦", "⟧"  # ⟦ ⟧ placeholder brackets; rejected in raw text outside quotes


def fail(message: str) -> CompilationError:
    return CompilationError(message)


# ---------------------------------------------------------------------------
# Layer A: lexical masking and normalization
# ---------------------------------------------------------------------------

QUOTE_MARK = re.compile(r'["“”]')


def mask_quotes(text: str) -> tuple[str, list[str]]:
    literals: list[str] = []
    pieces: list[str] = []
    position = 0
    while True:
        opening = QUOTE_MARK.search(text, position)
        plain = text[position:opening.start()] if opening else text[position:]
        if OPEN in plain or CLOSE in plain:
            raise fail("Reserved characters in rule text")
        pieces.append(plain)
        if opening is None:
            return "".join(pieces), literals
        mark = opening.group()
        if mark == "”":
            raise fail("Unbalanced quotation marks")
        end = text.find('"' if mark == '"' else "”", opening.end())
        if end == -1:
            raise fail("Unbalanced quotation marks")
        pieces.append(f" {OPEN}q{len(literals)}{CLOSE} ")
        literals.append(text[opening.end():end])
        position = end + 1


def normalize(masked: str) -> str:
    text = unicodedata.normalize("NFC", masked)
    text = text.translate({0x2019: "'", 0x2018: "'", 0x2014: " ", 0x2013: " ", 0x00A0: " "})
    text = re.sub(r"\s+", " ", text).strip().lower()
    return re.sub(r"\s+([,.;:])", r"\1", text)


# ---------------------------------------------------------------------------
# Layer B: outcome extraction (only outside quoted literals)
# ---------------------------------------------------------------------------

DECISION = re.compile(
    r"\b(approve|approved|approving|hold|held|holding|decline|declined|declining)\b"
    r"(?:\s+(?:it|this|that|them|the (?:event|transfer|payment|transaction|cash-?out|request|one)))?"
    r"(?:\s+for\s+(?:the\s+|an\s+)?(?:analysts?|review|manual review|analyst review))?"
)
REASON = re.compile(
    r"(?:\b(?:as|for|with|under|citing|because of|on grounds of|reason)\s+)?(?:\b(?:an?|the)\s+)?"
    r"\b(account takeover|mule activity|social engineering scam|card testing|dormant reactivation)\b"
    r"|(?:\b(?:with|and|giving|citing)\s+)?\bno fraud reason\b"
)
REASONS = {
    "account takeover": "ACCOUNT_TAKEOVER", "mule activity": "MULE_ACTIVITY",
    "social engineering scam": "SOCIAL_ENGINEERING_SCAM", "card testing": "CARD_TESTING",
    "dormant reactivation": "DORMANT_REACTIVATION",
}
FREEZE = re.compile(
    r"\bfreez(?:e|es|ing)\s+(?:the|their|this|that|its|the customer's|the sending)\s+"
    r"(?:account|accounts)\b"
    r"|\b(?:the|their) account (?:should be |must be |is |gets |will be )?frozen\b"
)
STOP_TRUE = re.compile(
    r"\b(?:do not|don't|dont|never|not)\s+(?:check|evaluate|look at|consider|apply|run|process|go on to)\s+"
    r"(?:any\s+)?(?:further|more|other|later|remaining|subsequent|additional)\s+rules?"
    r"|\bno (?:further|more|other|later|remaining) rules? (?:is|are|should be|will be|get) (?:checked|evaluated)"
)
STOP_FALSE = re.compile(
    r"\bkeep(?:s|ing)?\s+(?:on\s+)?checking\s+(?:the\s+|any\s+)?(?:rest|remaining|other|later|further|subsequent)"
    r"(?:\s+(?:of\s+the\s+)?rules?)?"
    r"|\b(?:continue|carry on|go on)\s+(?:checking|evaluating|with)\s+(?:the\s+)?"
    r"(?:rest|remaining|other|later|further|next)(?:\s+(?:of\s+the\s+)?rules?)?"
)
MARK = f"{OPEN}o{CLOSE}"


def single(pattern: re.Pattern, text: str, what: str) -> list[re.Match]:
    found = list(pattern.finditer(text))
    if len(found) > 1:
        raise fail(f"{what} said more than once")
    return found


def extract_outcome(text: str) -> tuple[Outcome, bool, str]:
    decisions = list(DECISION.finditer(text))
    if len(decisions) > 1:  # "three things all hold:" is grammar; the outcome verb takes an object
        decisions = [m for m in decisions if re.match(r"\S+\s+\S", m.group(0))]
    if len(decisions) != 1:
        raise fail("Decision must be said exactly once")
    decision = {"a": "APPROVE", "h": "HOLD", "d": "DECLINE"}[decisions[0].group(1)[0]]
    reasons = list(REASON.finditer(text))
    if len(reasons) != 1:
        raise fail("Expected exactly one reason")
    reason = REASONS.get(reasons[0].group(1), "NONE") if reasons[0].group(1) else "NONE"
    freezes = single(FREEZE, text, "Freeze")
    stops = single(STOP_TRUE, text, "Stop")
    continues = single(STOP_FALSE, text, "Continue")
    if len(stops) + len(continues) != 1:
        raise fail("Stop flag must be said exactly once")
    spans = sorted(
        (m.span() for m in [*decisions, *reasons, *freezes, *stops, *continues]), key=lambda s: s[0]
    )
    for (_, end), (start, _) in zip(spans, spans[1:]):
        if start < end:
            raise fail("Overlapping outcome phrases")
    for start, end in reversed(spans):
        text = text[:start] + f" {MARK} " + text[end:]
    return Outcome(decision, reason, bool(freezes)), bool(stops), text


FILLER = set("""
    then and also so once that this it rule matches matched match if when in which case otherwise but
    only as well after afterwards is are true holds hold met the event happens applies yes that's
    happen does do you we should all of these conditions condition , : ; be must will would transfer payment
    transaction request one
""".split())
INTRO = re.compile(
    r"^(?:(?:and|but|so|then|also|,|:|;)\s*)*"
    r"(?:this (?:applies|happens) (?:when|if)\b"
    r"|(?:only\s+)?(?:if|when|whenever|where|in case|provided(?: that)?|should|in any case where)\b"
    r"|for (?:any|an|every|each|a) (?:event|transaction|payment|one|case) (?:where|in which|that|when)\b)?"
    r"\s*,?\s*"
)
SUFFIX_TOKEN = re.compile(r"\w+|[^\w\s]")
OUTCOME_LINKS = {"then", "and", "also", "so"}
OUTCOME_CLAUSES = {("in", "that", "case"), ("in", "which", "case")}


def strip_outcome_suffix(text: str) -> str:
    tokens = list(SUFFIX_TOKEN.finditer(text))
    while tokens:
        tail = tokens[-1].group()
        if tail in {",", ":", ";", "."} or tail in OUTCOME_LINKS:
            tokens.pop()
        elif len(tokens) >= 3 and tuple(token.group() for token in tokens[-3:]) in OUTCOME_CLAUSES:
            del tokens[-3:]
        else:
            break
    return text[:tokens[-1].end()] if tokens else ""


def isolate_condition(text: str) -> str:
    pieces = re.split(rf"{re.escape(MARK)}|[.!?](?=\s|$)", text)
    substantive = []
    for piece in pieces:
        words = re.findall(rf"{OPEN}[a-z]\d+{CLOSE}|[\w'+-]+|[,:;]", piece)
        if any(word not in FILLER for word in words):
            substantive.append(piece)
    if not substantive:
        raise fail("No condition")
    cleaned = [strip_outcome_suffix(INTRO.sub("", piece.strip())) for piece in substantive]
    cleaned = [piece for piece in cleaned if piece]
    if not cleaned:
        raise fail("No condition")
    # ponytail: separate condition chunks around the outcome are conjoined; the desk says one condition.
    return cleaned[0] if len(cleaned) == 1 else " and ".join(cleaned)


# ---------------------------------------------------------------------------
# Vocabulary: event types and enum values
# ---------------------------------------------------------------------------

EVENT_NAMES = [
    ("MFS_CASHOUT", r"mfs cash-? ?outs?|mfs cashouts?|cash-? ?outs?|cashouts?|cashed out|cashing out"),
    ("CARD_TXN", r"card payments?|card transactions?|card txns?|card purchases?|paid by card|card spends?"),
    ("BILL_PAY", r"bill payments?|bill pays?|paid (?:a |the )?bills?|bills? paid"),
    ("TRANSFER", r"transfers?|transferred|transferring"),
    ("LOGIN", r"log-?ins?|logged in|log in|logging in|sign-?ins?|signed in"),
    ("DEVICE_CHANGE", r"device changes?|changed (?:their |the |its )?devices?|device was changed"),
    ("SIM_SWAP", r"sim swaps?|sim (?:card )?(?:was |were |got |has been |had been )?(?:swapped|replaced)|swapped (?:their |the )?sim"),
    ("PASSWORD_RESET", r"password resets?|password (?:was |were |got |has been |had been )?reset|reset (?:their |the )?password"),
    ("BENEFICIARY_ADD", r"beneficiary adds?|beneficiary additions?"),
    ("SALARY_CREDIT", r"salary credits?"),
    ("REMITTANCE_IN", r"incoming remittances?|remittances?"),
    ("ANALYST_VERDICT", r"analyst verdicts?"),
]
EVENT_RE = re.compile("|".join(f"(?P<{kind}>\\b(?:{pattern})\\b)" for kind, pattern in EVENT_NAMES))
EVENT_ANY = "|".join(f"\\b(?:{pattern})\\b" for _, pattern in EVENT_NAMES)
OUTGOING = frozenset({"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"})
ARTICLE = r"(?:(?:a|an|the|any|made|make|sent|send|did|do|had|performed|other)\s+)?"
EVENT_LIST = re.compile(
    rf"{ARTICLE}(?:{EVENT_ANY})(?:(?:\s*,\s*(?:(?:or|and)\s+)?|\s+(?:or|and)\s+){ARTICLE}(?:{EVENT_ANY}))+"
)


def event_kinds(text: str) -> set[str]:
    kinds = {match.lastgroup for match in EVENT_RE.finditer(text)}
    if re.search(r"\boutgoing payments?\b|\bmoney-?out\b", text):
        kinds |= OUTGOING
    if re.search(r"\bmfs\b", text):  # MFS names only cash-outs in the keyword table
        kinds.add("MFS_CASHOUT")
    if not kinds and re.search(r"\bcard\b", text) and re.search(r"\b(?:payments?|purchases?|transactions?|spends?|charges?)\b", text):
        kinds.add("CARD_TXN")
    return kinds


DOMAINS: dict[str, list[tuple[str, str]]] = {
    "event.rail": [("NPSB", r"npsb"), ("BEFTN", r"beftn"), ("RTGS", r"rtgs"), ("INTERNAL", r"internal")],
    "event.customer.segment": [
        ("STUDENT", r"students?"), ("SALARIED", r"salaried"), ("BUSINESS", r"business(?:es)?"),
        ("ELDERLY", r"elderly"), ("EXPAT_FAMILY", r"expat[ _-]famil(?:y|ies)"), ("GENERAL", r"general"),
    ],
    "event.entry_mode": [("ONLINE", r"online"), ("POS", r"pos|point of sale|point-of-sale|in person|in store")],
    "event.verdict": [("FRAUD", r"fraud"), ("LEGIT", r"legit(?:imate)?")],
    "event.type": [(kind, pattern) for kind, pattern in EVENT_NAMES]
    + [("SESSION_START", r"session start"), ("SESSION_END", r"session end"), ("RULES_UPDATE", r"rules update"),
       ("BENEFICIARY_ADD", r"beneficiary add")],
}
BANDS = {"18-25": "18-25", "26-35": "26-35", "36-45": "36-45", "46-59": "46-59", "60+": "60+"}
ENUM_WORD = re.compile(
    r"\b(?:npsb|beftn|rtgs|internal|students?|salaried|business|elderly|expat[ _-]famil(?:y|ies)|general"
    r"|online|pos|point of sale|fraud|legit(?:imate)?)\b|" + EVENT_ANY
)
NEGATED_EQ = re.compile(
    r"\b(?:is not equal to|is not equal|isn't equal to|does not equal|doesn't equal|is something other than"
    r"|is anything other than|is other than|is different from)\b"
)


def domain_value(fact: str, text: str) -> str | None:
    found = []
    for value, pattern in DOMAINS.get(fact, []):
        for match in re.finditer(rf"\b(?:{pattern})\b", text):
            found.append((match.start(), value))
    values = {value for _, value in found}
    if len(values) == 1:
        return values.pop()
    return None


# ---------------------------------------------------------------------------
# Condition protection: parentheses, joined comparator words, bands, lists, enumerations
# ---------------------------------------------------------------------------

NUM = r"(?<![\w⟦.-])-?\d+(?![\w⟧])"
UNIT_WORD = r"(?:taka|minutes?|days?|times|percent)\b|%"
NUM_UNIT = rf"(?>(?:\s+(?:{UNIT_WORD}))?)"
SEP_RE = re.compile(r"(?:\s*,\s*(?:(?:and|or)\s+)?|\s+(?:and|or)\s+)")


@dataclass
class Store:
    quotes: list[str]
    slots: dict[str, object]

    def put(self, kind: str, value: object) -> str:
        name = f"{kind}{len(self.slots)}"
        self.slots[name] = value
        return f" {OPEN}{name}{CLOSE} "

    def restore(self, text: str, kinds: str = "pe") -> str:
        for _ in range(8):
            new = re.sub(
                rf"{OPEN}([{kinds}]\d+){CLOSE}",
                lambda m: self.slots[m.group(1)] if m.group(1)[0] == "e" else f"( {self.slots[m.group(1)]} )",
                text,
            )
            if new == text:
                break
            text = new
        return text


VALUE_ITEM = re.compile(
    rf"\s*(?:(?:the string\s+)?{OPEN}q(?P<q>\d+){CLOSE}|{OPEN}b(?P<b>\d+){CLOSE}"
    rf"|(?:the number\s+)?(?P<n>{NUM}){NUM_UNIT}(?!\s*or_)"
    rf"|(?P<lit>true|false|null)\b|(?P<w>(?:an?\s+)?(?:{ENUM_WORD.pattern})))"
)
LIST_INTRO = re.compile(
    r"\b(?:(?P<contains>contains?\s+(?:,?\s*ignoring case,?\s*)?any\s+of)"
    r"|(?:is|are|was|were|be)\s+(?P<neg>none of|not one of|not any of|one of|any of|among))"
    r"(?:\s+(?:these|the following|this list|the list))?"
    r"(?:\s+(?:values?|strings?|words?|phrases?|terms?|texts?|rails?|segments?|types?|options?|modes?|countries|categories|names?|banks?))?"
    r"\s*(?:,?\s*ignoring case)?\s*:?"
)
EMPTY_VALUES = re.compile(
    r"\b(?:(?P<contains>contains?\s+any\s+of)|(?:is|are|was)\s+(?P<neg>none of|one of|any of))\s+"
    r"(?:an|the)\s+empty\s+list(?:\s+of\s+(?:values|strings|words))?(?:\s*,?\s*(?:ignoring case\s*,?\s*)?"
    r"(?:which|that)\s+(?:is|gives)\s+(?:never|always)\s+(?:true|false))?"
)
EMPTY_GROUP = re.compile(
    r"\b(?:(?P<all>all)|any|at least one|any one)\s+of\s+(?:an|the)\s+empty\s+list\s+of\s+conditions?"
    r"(?:\s+(?:are|is)\s+(?:met|true))?(?:\s*,?\s*(?:which|that)\s+is\s+(?:never|always)\s+(?:true|false))?"
)
FILLERS = re.compile(
    r"\bon top of (?:both|all|each|either) of (?:those|these|them|that)\b|\b(?:with\s+)?both ends of the window included\b"
    r"|\bboth ends included\b|\bat the same time\b|\bin addition\b|\bas well\b"
)


def take_values(text: str, start: int, store: Store) -> tuple[list[tuple[str, object]], int]:
    items: list[tuple[str, object]] = []
    position = start
    while True:
        sep = SEP_RE.match(text, position) if items else None
        at = sep.end() if sep else position
        if items and not sep:
            break
        match = VALUE_ITEM.match(text, at)
        if not match:
            break
        if match.group("q") is not None:
            items.append(("str", store.quotes[int(match.group("q"))]))
        elif match.group("b") is not None:
            items.append(("str", store.slots[f"b{match.group('b')}"]))
        elif match.group("n") is not None:
            items.append(("int", int(match.group("n"))))
        elif match.group("lit") is not None:
            items.append(("lit", {"true": True, "false": False, "null": None}[match.group("lit")]))
        else:
            items.append(("word", match.group("w")))
        position = match.end()
    return items, position


PARENTHESIS = re.compile(r"[()]")


def protect_parentheses(text: str, store: Store) -> str:
    frames: list[list[str]] = [[]]
    position = 0
    for mark in PARENTHESIS.finditer(text):
        frames[-1].append(text[position:mark.start()])
        if mark.group() == "(":
            frames.append([])
        elif len(frames) > 1:
            inner = "".join(frames.pop())
            frames[-1].append(store.put("p", inner))
        else:
            raise fail("Unbalanced parentheses")
        position = mark.end()
    if len(frames) != 1:
        raise fail("Unbalanced parentheses")
    frames[0].append(text[position:])
    return "".join(frames[0])


def protect(text: str, store: Store) -> str:
    text = protect_parentheses(FILLERS.sub(" ", text), store)
    text = re.sub(r"\bor (more|greater|higher|above|over|later|older|less|fewer|lower|below|under|earlier|younger)\b",
                  r"or_\1", text)
    text = re.sub(r"\b(?:missing or null|null or missing)\b", "missing_or_null", text)
    text = re.sub(r"\bcity(?: or |/)district\b|\bdistrict(?: or |/)city\b", "city_district", text)
    text = re.sub(
        r"(?<![\w-])(?:(18)\s*(?:-|to)\s*(25)|(26)\s*(?:-|to)\s*(35)|(36)\s*(?:-|to)\s*(45)|(46)\s*(?:-|to)\s*(59))(?![\w-])",
        lambda m: store.put("b", "-".join(g for g in m.groups() if g)), text,
    )
    text = re.sub(
        r"\b(aged|age band(?: of| is)?|ages?|in the age band|age group)\s+60\s*(?:or_more|or_older|and over|and older|and above|plus)\b"
        r"|(?<![\w-])60\+",
        lambda m: (m.group(1) or "") + store.put("b", "60+"), text,
    )
    text = EMPTY_GROUP.sub(lambda m: store.put("A" if m.group("all") else "Y", None), text)
    text = EMPTY_VALUES.sub(
        lambda m: store.put("l", ("contains_any" if m.group("contains") else
                                  "not_in" if m.group("neg") == "none of" else "in", [])), text,
    )
    position = 0
    while (match := LIST_INTRO.search(text, position)):
        items, end = take_values(text, match.end(), store)
        if not items:
            position = match.end()
            continue
        negative = match.group("neg") in {"none of", "not one of", "not any of"}
        op = "contains_any" if match.group("contains") else "not_in" if negative else "in"
        token = store.put("l", (op, items))
        text = text[:match.start()] + token + text[end:]
        position = match.start() + len(token)
    text = EVENT_LIST.sub(lambda m: store.put("e", m.group(0)), text)
    return re.sub(r"\s+", " ", text).strip()


# ---------------------------------------------------------------------------
# Layer E: recursive grouping parser
# ---------------------------------------------------------------------------

NUMWORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
TOKEN = re.compile(rf"{OPEN}[a-zA-Z]\d+{CLOSE}|[\w'+-]+|[,:;]")
NOT_PHRASES = [
    "it is not the case that", "it's not the case that", "it isn't the case that", "it is not true that",
    "it's not true that", "not the case that",
]
ALL_HEADS = ["all of these", "all of the following", "all the following", "each of these", "every one of these",
             "all of these things", "both of these"]
ANY_HEADS = ["any one of these", "any of these", "at least one of these", "any one of the following",
             "any of the following", "at least one of the following", "one of these", "either of these"]
HEAD_TAIL = set("things conditions are is true hold holds apply applies met come together happen all of the following".split())
HEAD_SAFE = set("things conditions are is true hold holds apply applies met come together happen".split())
MODIFIER_START = re.compile(
    r"^(?:including|counting|not counting|excluding|plus|this one|the current|ignoring|together with|along with|with this|measured in minutes"
    r"|is|are|was|were|has|had|have|in|whose|which|from|to|of|on|with|for|during|by|made|sent|equals|contains)\b"
)


class Parser:
    def __init__(self, text: str, store: Store):
        self.tokens = TOKEN.findall(text)
        self.position = 0
        self.store = store

    def peek(self, offset: int = 0) -> str | None:
        index = self.position + offset
        return self.tokens[index] if index < len(self.tokens) else None

    def starts(self, phrase: str) -> bool:
        words = phrase.split()
        return self.tokens[self.position:self.position + len(words)] == words

    def eat_phrase(self, phrases: list[str]) -> bool:
        for phrase in sorted(phrases, key=lambda p: -len(p.split())):
            if self.starts(phrase):
                self.position += len(phrase.split())
                return True
        return False

    def eat_head_tail(self) -> None:
        offset = 0
        while self.peek(offset) in HEAD_TAIL:
            offset += 1
        if self.peek(offset) == ":":
            self.position += offset + 1
            return
        while self.peek() in HEAD_SAFE:
            self.position += 1

    def parse(self) -> Condition:
        items, conj = self.parse_list(None)
        if self.position != len(self.tokens):
            raise fail(f"Unparsed condition text near {' '.join(self.tokens[self.position:self.position + 6])!r}")
        if len(items) == 1:
            return items[0]
        if conj == "or" and self.tokens[0] == "either" and isinstance(items[0], AnyOf):
            return AnyOf((*items[0].children, *items[1:]))
        return (AnyOf if conj == "or" else All)(tuple(items))

    def read_seps(self) -> tuple[bool, str | None]:
        consumed, conj = False, None
        while self.peek() in {",", ";", "and", "or"}:
            token = self.tokens[self.position]
            if token in {"and", "or"}:
                if conj is not None:
                    break
                conj = token
            consumed = True
            self.position += 1
        return consumed, conj

    def parse_list(self, limit: int | None, conj: str | None = None) -> tuple[list[Condition], str | None]:
        items = [self.parse_item()]
        while self.position < len(self.tokens) and (limit is None or len(items) < limit):
            saved = self.position
            consumed, word = self.read_seps()
            if not consumed or self.position >= len(self.tokens):
                self.position = saved if not consumed else self.position
                break
            if word is not None:
                if conj is not None and word != conj:
                    self.position = saved
                    break
                conj = word
            items.append(self.parse_item())
        return items, conj

    def binary(self, word: str) -> list[Condition]:
        left = self.parse_item()
        _, conjunction = self.read_seps()
        if conjunction != word:
            raise fail(f"Group needs '{word}'")
        # Each paired marker owns exactly two children. The next separator
        # belongs to the surrounding spoken list or enclosing group.
        return [left, self.parse_item()]

    def parse_item(self) -> Condition:
        token = self.peek()
        if token is None:
            raise fail("Condition ended early")
        if token.startswith(OPEN) and token[1] == "A":
            self.position += 1
            return All(())
        if token.startswith(OPEN) and token[1] == "Y":
            self.position += 1
            return AnyOf(())
        if self.eat_phrase(NOT_PHRASES):
            return Not(self.parse_item())
        word = token
        if word in NUMWORDS or (word in {"any", "one", "at"} and self.count_head()):
            return self.parse_counted()
        if word == "both" and self.peek(1) not in {"of"}:
            self.position += 1
            return All(tuple(self.binary("and")))
        if word == "either" and self.peek(1) not in {"of"}:
            self.position += 1
            return AnyOf(tuple(self.binary("or")))
        if self.eat_phrase(ANY_HEADS):
            self.eat_head_tail()
            items, _ = self.parse_list(None)
            return AnyOf(tuple(items))
        if self.eat_phrase(ALL_HEADS):
            self.eat_head_tail()
            items, _ = self.parse_list(None)
            return All(tuple(items))
        return self.parse_leaf()

    def count_head(self) -> bool:
        for offset in range(1, 5):
            if self.peek(offset) in NUMWORDS and self.peek(offset + 1) in {"things", "conditions"}:
                return True
        return False

    def parse_counted(self) -> Condition:
        any_group = False
        while self.peek() not in NUMWORDS:
            any_group = True
            self.position += 1
        count = NUMWORDS[self.tokens[self.position]]
        if self.peek(1) not in {"things", "conditions"}:
            return self.parse_leaf()
        self.position += 1
        self.eat_head_tail()
        items, conj = self.parse_list(count)
        if len(items) != count:
            raise fail("Spoken list count does not match")
        return (AnyOf if any_group or conj == "or" else All)(tuple(items))

    def parse_leaf(self) -> Condition:
        words = []
        while self.position < len(self.tokens):
            token = self.tokens[self.position]
            if token in {"and", "or", ";", ":"}:
                break
            if token == ",":
                rest = " ".join(self.tokens[self.position + 1:self.position + 4])
                if not MODIFIER_START.match(rest):
                    break
            words.append(token)
            self.position += 1
        if not words:
            raise fail("Empty condition")
        return parse_leaf(" ".join(words), self.store)


# ---------------------------------------------------------------------------
# Layer D: comparison interpretation
# ---------------------------------------------------------------------------

UP = {"more", "greater", "higher", "above", "over", "later", "older"}
REL_POST = re.compile(
    rf"(?P<num>{NUM})(?P<unit>(?:\s+(?!or_)[a-z%'-]+){{0,3}}?)\s+or_(?P<w>more|greater|higher|above|over|later|older"
    r"|less|fewer|lower|below|under|earlier|younger)\b"
)
REL_PRE = re.compile(
    r"\b(?P<w>at least|no less than|not less than|no fewer than|not fewer than|a minimum of|minimum of"
    r"|at most|no more than|not more than|no greater than|not greater than|a maximum of|maximum of"
    r"|more than|greater than|higher than|larger than|bigger than|exceeds|exceeding"
    r"|less than|fewer than|lower than|smaller than)\s+(?:the number\s+)?" + rf"(?P<num>{NUM})(?P<unit> taka\b)?"
)
PRE_OPS = {
    "at least": "gte", "no less than": "gte", "not less than": "gte", "no fewer than": "gte",
    "not fewer than": "gte", "a minimum of": "gte", "minimum of": "gte",
    "at most": "lte", "no more than": "lte", "not more than": "lte", "no greater than": "lte",
    "not greater than": "lte", "a maximum of": "lte", "maximum of": "lte",
    "more than": "gt", "greater than": "gt", "higher than": "gt", "larger than": "gt", "bigger than": "gt",
    "exceeds": "gt", "exceeding": "gt",
    "less than": "lt", "fewer than": "lt", "lower than": "lt", "smaller than": "lt",
}
EQUALITY = re.compile(
    r"\b(?P<w>is not equal to|is not equal|isn't equal to|does not equal|doesn't equal|is something other than"
    r"|is anything other than|is other than|is different from|is equal to|equals|equal to|is exactly|is set to"
    r"|is|are|was|were)\s+"
    rf"(?:(?P<number>(?:the number\s+)?{NUM})(?P<unit>{NUM_UNIT})(?!\s*or_)"
    rf"|(?P<literal>(?:the string\s+)?{OPEN}q\d+{CLOSE}|(?:the (?:boolean|value)\s+)?(?:true|false|null)\b))"
)
HISTORY_CARDINAL = re.compile(
    rf"(?P<count>{NUM})(?=\s+(?:(?:earlier|previous|prior|failed|successful)\s+)*(?:{EVENT_ANY}|outgoing payments?\b))"
)
LOGIN_CARDINAL = re.compile(rf"\b(?:log in|logged in|sign in|signed in)\s+(?:exactly\s+)?(?P<count>{NUM})(?=\s+times?\b)")
MISSING = re.compile(r"\b(?:is|are|was|were)\s+(?:missing_or_null|missing|absent|not present|not set)\b")
LIST_TOKEN = re.compile(rf"{OPEN}l(\d+){CLOSE}")
BAND_EQ = re.compile(
    r"(?:\b(?P<w>is not equal to|isn't equal to|does not equal|is something other than|is anything other than"
    rf"|is different from|is equal to|equals|is)\s+)?{OPEN}b(?P<b>\d+){CLOSE}"
)


@dataclass
class Match:
    op: str
    value: Value
    start: int
    end: int
    keep: str = ""  # unit words left behind for grounding (e.g. "minutes ago")


def literal(text: str, store: Store) -> Value:
    text = re.sub(r"^the (?:string|number|boolean|value)\s+", "", text.strip())
    if (quote := re.fullmatch(rf"{OPEN}q(\d+){CLOSE}", text)):
        return store.quotes[int(quote.group(1))]
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return {"true": True, "false": False, "null": None}[text]


def comparisons(text: str, store: Store) -> list[Match]:
    found: list[Match] = []
    taken = [False] * len(text)

    def add(match: Match) -> None:
        if any(taken[match.start:match.end]):
            return
        for index in range(match.start, match.end):
            taken[index] = True
        found.append(match)

    for m in LIST_TOKEN.finditer(text):
        op, items = store.slots[f"l{m.group(1)}"]
        add(Match(op, items, m.start(), m.end()))
    for m in BAND_EQ.finditer(text):
        word = m.group("w") or ""
        op = "neq" if any(neg in word for neg in ("not", "other", "different", "n't")) else "eq"
        add(Match(op, store.slots[f"b{m.group('b')}"], m.start(), m.end()))
    for m in MISSING.finditer(text):
        add(Match("is_missing", None, m.start(), m.end()))
    for m in REL_POST.finditer(text):
        op = "gte" if m.group("w") in UP else "lte"
        add(Match(op, int(m.group("num")), m.start(), m.end(), m.group("unit")))
    for m in REL_PRE.finditer(text):
        add(Match(PRE_OPS[m.group("w")], int(m.group("num")), m.start(), m.end(), m.group("unit") or ""))
    for m in EQUALITY.finditer(text):
        word = m.group("w")
        op = "neq" if any(neg in word for neg in ("not", "other", "different", "n't")) else "eq"
        add(Match(
            op, literal(m.group("number") or m.group("literal"), store),
            m.start(), m.end(), m.group("unit") or "",
        ))
    if WINDOW.search(text):
        for pattern in (HISTORY_CARDINAL, LOGIN_CARDINAL):
            for cardinal in pattern.finditer(text):
                start, end = cardinal.span("count")
                add(Match("eq", int(cardinal["count"]), start, end))
    return sorted(found, key=lambda match: match.start)


FILTER_CONTEXT = re.compile(
    r"\b(?:whose|which|where (?:the|its|their)|with (?:an? |the )?amounts?(?: of)?|worth|each(?: of)?"
    r"|that (?:were|was|are|is|had|have))\b[^,]{0,40}$"
)


def main_comparison(text: str, matches: list[Match]) -> Match | None:
    if len(matches) <= 1:
        return matches[0] if matches else None
    remaining = [
        m for m in matches
        if not FILTER_CONTEXT.search(text[:m.start])
        and not re.search(rf"(?:{EVENT_ANY})\s+of\s*$", text[max(0, m.start - 80):m.start])
        and not (m.op == "is_missing" and re.search(r"first[-_ ]seen|first paid", text[max(0, m.start - 40):m.start]))
    ]
    if len(remaining) == 1:
        return remaining[0]
    return (remaining or matches)[-1]


def parse_leaf(raw: str, store: Store) -> Condition:
    text = re.sub(r"\s+", " ", store.restore(raw)).strip(" ,")
    text = re.sub(r",?\s*ignoring case\b", "", text)
    matches = comparisons(text, store)
    chosen = main_comparison(text, matches)
    if chosen is None and (alternatives := event_alternatives(text)):
        return AnyOf(tuple(Compare("event.type", "eq", value) for value in alternatives))
    if chosen is None and len(quoted := re.findall(rf"{OPEN}q(\d+){CLOSE}", text)) == 1:
        position = text.index(f"{OPEN}q{quoted[0]}{CLOSE}")
        chosen = Match("eq", store.quotes[int(quoted[0])], position, position + len(f"{OPEN}q{quoted[0]}{CLOSE}"))
    if chosen is None:
        description = text
    else:
        keep = re.sub(r"\btaka\b", "", chosen.keep)
        description = text[:chosen.start] + f" {keep} " + text[chosen.end:]
    description = re.sub(r"\s+", " ", description).strip(" ,")
    fact = ground(description, chosen)
    if chosen is None:
        op, value = implicit(fact, description)
    else:
        op, value = chosen.op, chosen.value
        if isinstance(value, list):
            value = [resolve_item(fact, kind, item) for kind, item in value]
    return Compare(fact, op, value)


def resolve_item(fact: str, kind: str, item: object) -> Value:
    if kind != "word":
        return item  # typed literal kept exactly
    value = domain_value(fact, item) if fact in DOMAINS else None
    if value is None:
        raise fail(f"Unrecognized list value {item!r}")
    return value


# ---------------------------------------------------------------------------
# Layer C: semantic grounding against the official keyword table
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Spec:
    name: str
    agg: str
    kinds: frozenset[str]
    window: int | None = None
    include: bool = False
    filt: str | None = None
    field: str | None = None
    key: str = "account"


def spec(name, agg, kinds, window=None, include=False, filt=None, field=None, key="account") -> Spec:
    return Spec(name, agg, frozenset(kinds), window, include, filt, field, key)


T, M, C, B, L = "TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY", "LOGIN"
SPECS = [
    spec("f.agents_90m", "distinct", {M}, 90, True, field="agent"),
    spec("f.bills_20m", "count", {B}, 20),
    spec("f.card_30m", "count", {C}, 30, key="card"),
    spec("f.card_cnt_5m", "count", {C}, 5, key="card"),
    spec("f.card_count_10m", "count", {C}, 10, key="card"),
    spec("f.card_max_120m", "max", {C}, 120, True, key="card"),
    spec("f.card_max_30m", "max", {C}, 30, key="card"),
    spec("f.card_txn_15m", "count", {C}, 15, key="card"),
    spec("f.cash_count_60m", "count", {M}, 60, key="customer"),
    spec("f.cash_max_45m", "max", {M}, 45),
    spec("f.cashouts_10m", "count", {M}, 10),
    spec("f.cp_senders_30m", "distinct", {T}, 30, True, field="account", key="payee"),
    spec("f.cust_amt_60m", "sum", {T, L}, 60, key="customer"),
    spec("f.dev_big_60m", "count", {T, M}, 60, filt="big", key="device"),
    spec("f.dev_fail_30m", "count", {L}, 30, filt="failed", key="device"),
    spec("f.dev_people_60m", "distinct", {L, T}, 60, field="customer", key="device"),
    spec("f.devices_60m", "distinct", {L}, 60, field="device", key="customer"),
    spec("f.failed_25m", "count", {L}, 25, filt="failed", key="customer"),
    *[spec(f"f.failed_logins_{n}m", "count", {L}, n, filt="failed", key="customer") for n in (20, 30, 45, 60)],
    spec("f.last_memo", "latest", {T}, field="memo"),
    spec("f.last_out_memo", "latest", {T, M}, field="memo"),
    spec("f.last_reset_method", "latest", {"PASSWORD_RESET"}, field="method", key="customer"),
    spec("f.mins_since_device_change", "minutes", {"DEVICE_CHANGE"}, key="customer"),
    spec("f.mins_since_fail", "minutes", {L}, filt="failed", key="customer"),
    spec("f.mins_since_login", "minutes", {L}, filt="success", key="customer"),
    spec("f.mins_since_out", "minutes", OUTGOING),
    spec("f.mins_since_reset", "minutes", {"PASSWORD_RESET"}, key="customer"),
    spec("f.mins_since_sim_swap", "minutes", {"SIM_SWAP"}, key="customer"),
    spec("f.new_device", "latest", {"DEVICE_CHANGE"}, field="new_device", key="customer"),
    spec("f.out_cnt_60m", "count", OUTGOING, 60),
    *[spec(f"f.out_count_{n}m", "count", OUTGOING, n) for n in (10, 15, 20, 25, 30)],
    spec("f.out_new_sum_90m", "sum", {T}, 90, filt="newpayee"),
    spec("f.out_sum_30m_inc", "sum", OUTGOING, 30, True),
    *[spec(f"f.out_sum_{n}m", "sum", OUTGOING, n) for n in (15, 30, 60, 90)],
    spec("f.payers_60m", "distinct", {T}, 60, field="account", key="payee"),
    spec("f.senders_15m", "distinct", {T}, 15, True, field="account", key="payee"),
    spec("f.senders_to_cp_60m", "distinct", {T}, 60, True, field="account", key="payee"),
    spec("f.small_card_10m", "count", {C}, 10, filt="small", key="card"),
    spec("f.tr_max_60m", "max", {T}, 60),
]

CURRENT = re.compile(
    r"\b(?:this|the current|the present|the same)\s+(?:one|event|transfer|payment|transaction|login|cash-? ?out"
    r"|card payment|bill payment|mfs cash-? ?out)\b(?:'s)?"
)
INCLUDE = re.compile(
    r"(?<!not )\b(?:including|counting|plus|together with|along with|as well as|inclusive of)\s+(?:this|the current|the present)\b"
    r"|\b(?:this|the current|the present) (?:one|event|transfer|payment)(?: itself)?(?: also)? (?:is )?(?:included|counts|counted)\b"
    r"|\bcurrent (?:one|event|transfer|payment) (?:also )?(?:counts|included)\b"
    r"|\(\s*(?:and|plus|including) (?:this|the current|the present) (?:one|event|transfer|payment|cash-? ?out|card payment)\s*\)"
)
EXCLUDE = re.compile(
    r"\bnot (?:counting|including)\b|\bexcluding\b|\b(?:this|the current) (?:one|event|transfer|payment) "
    r"(?:does not|doesn't|is not|isn't) (?:count|counted|included)"
)
WINDOW = re.compile(r"(?<![\w-])(\d+)\s*-?\s*minutes?\b")
MINUTES_AGG = re.compile(
    r"\bminutes? (?:ago|since|have passed|had passed|passed|elapsed|have gone by|went by)\b"
    r"|\bin minutes\b|\bhow (?:many minutes|long)\b|\bminutes? (?:after|from|before|earlier|prior)\b|\bminutes? (?:since|after)\b"
)
FIELD_LATEST = [("memo", r"\bmemo|\bnote\b"), ("method", r"\bmethod|\bhow\b.*\breset|\bway\b.*\breset"),
                ("new_device", r"\bnew device|device (?:after|it was moved to|they moved to|they changed to)|device change (?:moved|switched|changed) to")]
DISTINCT_FIELD = [("agent", r"agents?"), ("account", r"(?:sending |sender |source )?accounts?|senders?|payers?|sending"),
                  ("customer", r"customers?|people|persons?|users?|clients?"), ("device", r"devices?|phones?|handsets?")]
KEY_WORDS = {"device": r"\bdevices?\b", "card": r"\bcards?\b(?! payments?)", "payee": r"\bpayee|\bcounterparty|\brecipient",
             "account": r"\baccounts?\b", "customer": r"\bcustomers?\b|\bthey\b|\btheir\b"}


GROUP_ENTITY = (
    r"(?:payee(?:'s)?(?: account)?|counterparty(?:'s)?(?: account)?|recipient(?:'s)?(?: account)?"
    r"|receiving account|(?:customer's |sending |source )?account|customer|card|device|merchant|bank|(?:mfs )?agent)"
)
# Explicit grouping markers accept unknown keys so they can be rejected. A
# deictic reference needs grouping context, and a bare subject must lead the leaf.
GROUP_KEY = re.compile(
    rf"\b(?:same|per|grouped by) (?:the |this )?(?:current )?(?P<entity>{GROUP_ENTITY}|[a-z][\w-]*)\b(?!'s)"
    rf"|(?:^|\b(?:of|from|by|on|at|for|with|to|using) )"
    rf"(?:this|current|the current) (?P<reference>{GROUP_ENTITY})\b(?!'s)"
    r"|^(?:the |this |their )?(?:customer's )?(?P<subject>account|customer|card|device) "
    r"(?=(?:already )?(?:has|had|made|logged|sent|was used)\b)"
)
BIG_FILTER = re.compile(r"\b(?:at least 10000|10000(?: taka)? or_more)\b")
SMALL_FILTER = re.compile(r"\b(?:no more than 100|at most 100|100(?: taka)? or_less)\b")
NEW_PAYEE_FILTER = re.compile(
    r"never (?:paid|sent|transferred)|new payees?|not (?:yet )?paid before|"
    r"(?:had|has)(?: not|n't) (?:paid|sent)|first time|never been paid"
    r"|(?:no|without(?: a)?) first[-_ ]seen(?: date)?"
    r"|first[-_ ]seen(?: date)? (?:is|was) (?:missing_or_null|missing|null|absent)"
)
OTHER_AGGREGATION = re.compile(r"\b(?:average|mean|median|minimum|smallest|lowest|earliest|first) (?:amount|payment|transfer|cash-out)\b")


def explicit_keys(text: str) -> set[str]:
    keys = set()
    for match in GROUP_KEY.finditer(text):
        label = match["entity"] or match["reference"] or match["subject"]
        if label.startswith(("payee", "recipient", "counterparty", "receiving")):
            keys.add("payee")
        elif label.endswith("account"):
            keys.add("account")
        else:
            keys.add(label)
    return keys


def feature(description: str, money: bool = False) -> str | None:
    text = CURRENT.sub(" this_one ", description)
    kinds = event_kinds(text)
    if re.search(r"\bfail(?:ed|s|ing|ure)?\b|unsuccessful|did not (?:work|succeed)|didn't (?:work|succeed)"
                 r"|success (?:equals|is|was|were) false|wrong password", text):
        kinds.add(L)
        filt = "failed"
    elif re.search(r"\bsuccessful(?:ly)?\b|\bsucceeded\b|\bworked\b|success (?:equals|is|was|were) true", text):
        filt = "success"
    elif BIG_FILTER.search(text):
        filt = "big"
    elif SMALL_FILTER.search(text):
        filt = "small"
    elif NEW_PAYEE_FILTER.search(text):
        filt = "newpayee"
    elif REL_PRE.search(text) or REL_POST.search(text) or re.search(r"\b(?:whose|filtered by|first[-_ ]seen)\b", text):
        filt = "unsupported"
    else:
        filt = None
    windows = [int(n) for n in WINDOW.findall(text)]
    window = windows[0] if windows else None
    field = next((name for name, pattern in FIELD_LATEST if re.search(pattern, text)), None)
    if window is not None and OTHER_AGGREGATION.search(text):
        agg = "unsupported"
    elif window is None and MINUTES_AGG.search(text):
        agg = "minutes"
    elif window is None and field and re.search(r"\b(?:latest|last|most recent|previous|prior|earlier)\b", text):
        agg = "latest"
    elif re.search(r"\b(?:different|distinct|unique|separate)\b", text):
        agg = "distinct"
    elif re.search(r"\b(?:largest|biggest|highest|maximum|max|greatest|single largest)\b", text):
        agg = "max"
    elif re.search(r"\b(?:total(?:s|l?ed|l?ing)?|sum|combined|altogether|add(?:s|ed)? up|in all|summed|together)\b", text):
        agg = "sum"
    # The compared value is in Taka, so the measure is a money total, not a count.
    elif window is not None and filt not in {"big", "small"} and (
        money or re.search(r"\b(?:worth|taka|amounts?)\b|how much", text)
    ):
        agg = "sum"
    elif window is not None:
        agg = "count"
    else:
        return None
    if not kinds:
        return None
    if agg != "distinct" and agg != "latest":
        field = None
    if agg == "distinct":
        noun = re.search(r"\b(?:different|distinct|unique|separate)\s+(?:mfs\s+)?([\w-]+(?:\s[\w-]+)?)", text)
        field = None
        if noun:
            field = next((name for name, pattern in DISTINCT_FIELD if re.match(pattern, noun.group(1))), None)
    include = bool(INCLUDE.search(description))
    exclude = bool(EXCLUDE.search(description))
    keys = explicit_keys(text)
    candidates = [
        s for s in SPECS
        if s.agg == agg and s.kinds == kinds and s.filt == filt and s.field == field
        and s.window == window and s.include == include and not (include and exclude)
        and (not keys or keys == {s.key})
    ]
    if len(candidates) > 1:
        mentioned = {key for key, pattern in KEY_WORDS.items() if re.search(pattern, text)}
        narrowed = [candidate for candidate in candidates if candidate.key in mentioned]
        if len(narrowed) == 1:
            return narrowed[0].name
    elif candidates:
        return candidates[0].name
    # A recognized history measure over a window, filter or event mix the table does not define.
    label = "_".join(sorted(k.lower() for k in kinds))
    return f"undefined.{agg}_{label}_{filt or 'all'}_{window if window is not None else 'na'}m"


PAYEE = r"\b(?:payee|counterparty|recipient|receiving account|beneficiary account)"
EVENT_FIELD_RULES: list[tuple[str, str]] = [
    ("event.type", r"\b(?:event type|type of (?:the |this )?event|kind of event|event's type|type of this event)\b"),
    ("counterparty.mins_since_beneficiary_add",
     r"^(?=.*\bminutes?\b)(?=.*(?:beneficiar|added (?:this|the|that) payee|saved (?:this|the|that) payee|added .* as a payee))"),
    ("counterparty.first_seen_days", r"^(?=.*\bdays?\b)(?=.*(?:first (?:paid|sent|transferred|paying)|first[-_ ]seen))"),
]
FIRST_SEEN = re.compile(r"\bfirst (?:paid|sent|transferred)|\bfirst[-_ ]seen|\bfirst payment date")
HOME_LOCATION = re.compile(r"\bhome\b|\busual (?:city_district|city|district|location|place|area|town)\b")
LOCATION_RELATION = re.compile(
    r"\b(?:in|at|from|outside|away|elsewhere|originat(?:es?|ed)|comes? from|matches?|differs? from|other than|not the)\b"
)
AWAY = re.compile(
    r"\b(?:away|outside|elsewhere|other than|different from|differs? from)\b"
    r"|(?:\bnot\b|n't\b)\s+(?:(?:made|originat(?:e|ed)|occur(?:red)?|take place|come|the)\s+)?"
    r"(?:in|at|from|match|home|usual|customer)\b"
)
MONEY_EVENT = r"(?:event|transaction|transfer|(?:card |bill )?payment|(?:mfs )?cash-?out|salary credit|(?:incoming )?remittance)"
TRANSACTION_AMOUNT = (
    rf"^(?:the |this |its )?(?:{MONEY_EVENT}(?:'s)? )?(?:amount|value|sum)"
    rf"(?: (?:of|for) (?:the |this |current )?{MONEY_EVENT})?(?: in (?:whole )?taka)?"
    r"(?: (?:is|was|were|equals|(?:is )?equal to))?$|^how much\b"
)
LATE_RULES: list[tuple[str, str]] = [
    ("counterparty.is_new", r"never (?:paid|sent|transferred)|new payee|(?:payee|counterparty|recipient) (?:is|was) (?:a )?new"
     r"|not (?:yet )?paid before|first (?:transfer|payment) to (?:this|the) (?:payee|counterparty)"
     r"|(?:has|have|had)(?: not|n't) (?:paid|sent)|first time (?:paying|sending)|first-time payee|paid before"),
    ("counterparty.confirmed_fraud", r"confirmed|fraudster|known fraud|proven fraud"),
    ("account.balance", r"\bbalance\b|could (?:still )?spend|available (?:funds|money|amount)|spendable"),
    ("txn.amount_pct_of_monthly_avg", r"percent|percentage|%|\bpct\b|per ?cent"),
    ("event.customer.avg_monthly_out", r"average monthly|monthly average|avg[_ ]monthly|usual monthly|monthly outgoing"),
    ("txn.hour", r"\bhour\b|o'?clock|\bclock\b|time of day"),
    ("event.customer.account_age_days", r"account (?:was )?(?:opened|created)|account age|account_age|days old|age of (?:the|their) account|opened|\baccount(?:'s)? age\b|\bage in days\b"),
    ("event.customer.last_active_days", r"last active|last activity|inactive|dormant|last_active|last used|active before"),
    ("event.account_id", r"^(?:(?:the |this )?customer's |(?:the |this )?event's |the |this |their |its )?"
     r"(?:own account|account (?:id|number)|(?:sending|source) account(?: id| number)?|account it came from)$"),
    ("event.customer.segment", r"\bsegment\b|students?\b|\bsalaried\b|\bbusiness\b|\belderly\b|\bexpat|\bgeneral\b"),
    ("event.customer.age_band", rf"\bage band\b|\baged?\b|\bage group\b|{OPEN}b\d+{CLOSE}"),
    ("event.rail", r"\brails?\b|\bnpsb\b|\bbeftn\b|\brtgs\b|\binternal\b"),
    ("event.memo", r"\bmemo\b|\bnote\b|\bwrote\b|message|free text"),
    ("event.beneficiary.bank", r"^(?=.*\bsaved\b)(?=.*\bbank\b)"),
    ("event.beneficiary.name", r"^(?=.*\bsaved\b)(?=.*\bname\b)"),
    ("event.counterparty.bank", rf"^(?=.*{PAYEE})(?=.*\bbank\b)"),
    ("event.counterparty.name", rf"^(?=.*{PAYEE})(?=.*\bname\b)"),
    ("event.counterparty.account_id", r"^(?:the |this |that )?(?:payee|counterparty|recipient|receiving account)"
     r"(?:'s)?(?: account)?(?: (?:id|identifier|number))?$|\bwhich (?:payee|counterparty|recipient)\b"),
    ("event.beneficiary.bank", r"^(?=.*(?:beneficiar|saved))(?=.*\bbank\b)"),
    ("event.beneficiary.name", r"^(?=.*(?:beneficiar|saved))(?=.*\bname\b)"),
    ("event.beneficiary.account_id", r"beneficiar|saved (?:as a )?payee"),
    ("event.agent_id", r"^(?:the |this )?(?:mfs )?agent(?:'s)?(?: (?:id|identifier|number)| who paid (?:the|this) cash out)?$"
     r"|\bwhich (?:mfs )?agent\b"),
    ("event.merchant.category", r"^(?=.*merchant)(?=.*(?:categor|sells|kind|type))|merchant category|what the merchant sells"),
    ("event.merchant.country", r"^(?=.*merchant)(?=.*countr)"),
    ("event.merchant.id", r"^(?:the |this )?merchant(?:'s)?(?: (?:id|identifier|number))?$|\bwhich merchant\b"),
    ("event.entry_mode", r"entry mode|\bonline\b|point of sale|\bpos\b|in person|in store|how the card was used"),
    ("event.card_id", r"^(?:the |this )?card(?:'s)?(?: used| (?:id|identifier|number))?$|\bwhich card\b"),
    ("event.biller_category", r"\bbill(?:er)?\b|\bbills\b"),
    ("event.source_country", r"remittance|source country|from abroad|\bcountry\b"),
    ("event.source", r"\bsalary\b.*\b(?:source|from|payer|paid by|sender)\b|employer|who paid|\bsource\b"),
    ("event.success", r"\bsuccess|succeed|\bworked\b|\bfail|unsuccessful"),
    ("event.old_device_id", r"old device|previous device|device before|former device|from which device"),
    ("event.new_device_id", r"new device|device after|device (?:they|the customer) (?:moved|changed|switched) to"),
    ("event.method", r"\bmethod\b|how (?:the|their) password was reset|\breset\b"),
    ("event.ref_seq", r"ref[_ ]seq|\bseq\b|sequence|refers to|is about|referenced event"),
    ("event.verdict", r"\bverdict\b"),
    ("event.device_id", r"^(?:the |this )?device(?:'s)?(?: used| (?:id|identifier|number))?$|\bwhich device\b"),
    ("event.geo", r"\bgeo\b|where (?:this|the|it) |location|\bcity\b|district|\bplace\b|\bmade from\b|\bmade in\b"),
    ("event.amount", TRANSACTION_AMOUNT),
    ("event.customer.id", r"customer(?:'s)? (?:id|identifier|number)|which customer|^(?:the |this )?customer$"),
    ("event.account_id", r"^(?:(?:the |this )?customer's |the |this |their )?account$"),
]
TYPE_SUBJECT = r"(?:(?:the |this |the current )?event|it|this)"
TYPE_PHRASE = re.compile(
    rf"^(?:{TYPE_SUBJECT} (?:is|was)|it'?s)\s+(?:an?\s+)?(?:{EVENT_ANY})$"
)
TYPE_ALTERNATIVES = re.compile(rf"(?:{TYPE_SUBJECT} (?:is|was)|it'?s) either (.+)")


def event_alternatives(text: str) -> list[str]:
    match = TYPE_ALTERNATIVES.fullmatch(text)
    if not match or not EVENT_LIST.fullmatch(match[1]):
        return []
    return [event.lastgroup for event in EVENT_RE.finditer(match[1])]


def ground(description: str, chosen: Match | None) -> str:
    text = description
    if TYPE_PHRASE.fullmatch(text) or (
        chosen and chosen.op in {"in", "not_in"} and re.fullmatch(TYPE_SUBJECT, text)
    ):
        return "event.type"
    for name, pattern in EVENT_FIELD_RULES:
        if re.search(pattern, text):
            return name
    name = feature(text, money=bool(chosen and re.search(r"\btaka\b", chosen.keep or "")))
    if name is not None:
        return name
    if FIRST_SEEN.search(text):
        return "event.counterparty.first_seen"
    if HOME_LOCATION.search(text):
        return "txn.geo_is_home" if LOCATION_RELATION.search(text) else "event.customer.home_geo"
    for name, pattern in LATE_RULES:
        if re.search(pattern, text):
            return name
    if re.search(r"\bevent\b|\bit'?s an?\b|\bthis is an?\b", text) and EVENT_RE.search(text):
        return "event.type"
    # Nothing in the keyword table describes this measure: Rule Language §1.6 item 5 makes it missing.
    slug = re.sub(r"[^a-z0-9]+", "_", text).strip("_")[:60] or "fact"
    return f"undefined.{slug}"


def implicit(fact: str, description: str) -> tuple[str, Value]:
    negated = bool(NEGATED_EQ.search(description))
    if fact == "counterparty.is_new":
        known = re.search(r"(?<!never )(?<!not )(?:has|have|had)(?: already)? (?:paid|sent).* before|existing payee|known payee", description)
        return "eq", not known
    if fact == "counterparty.confirmed_fraud":
        return "eq", True
    if fact == "txn.geo_is_home":
        return "eq", not AWAY.search(description)
    if fact == "event.success":
        failed = re.search(r"\bfail|unsuccessful|did not (?:work|succeed)|didn't (?:work|succeed)|not successful"
                           r"|wasn't successful", description)
        return "eq", not failed
    if fact in DOMAINS:
        value = domain_value(fact, re.sub(r"\bevent type\b|type of (?:the |this )?event", " ", description))
        if value is not None:
            return ("neq" if negated else "eq"), value
    raise fail(f"No comparison in {description!r}")


# ---------------------------------------------------------------------------
# Layer G: cache keyed by exact text; frozen AST nodes make sharing safe
# ---------------------------------------------------------------------------


@lru_cache(maxsize=4096)
def translate(text: str, version: str = COMPILER_VERSION) -> tuple[Condition, Outcome, bool]:
    if type(text) is not str or len(text) > 20000:
        raise fail("Rule text must be a string of reasonable length")
    masked, quotes = mask_quotes(text)
    outcome, stop, rest = extract_outcome(normalize(masked))
    store = Store(quotes, {})
    body = isolate_condition(rest)
    body = protect(body, store)
    when = Parser(body, store).parse()
    if depth(when) > 6:
        raise fail("Nesting too deep")
    return when, outcome, stop


def depth(node: Condition) -> int:
    match node:
        case All(children) | AnyOf(children):
            return 1 + max((depth(child) for child in children), default=0)
        case Not(child):
            return 1 + depth(child)
    return 1


class RuleCompiler:
    """Production compiler: deterministic, local, and cached by exact rule text."""

    async def compile(self, ruleset: SpokenRuleset) -> CompiledRuleset:
        default = supplied_default(ruleset)
        rules = []
        for spoken in ruleset["rules"]:
            try:
                when, then, stop = translate(spoken["text"])
            except Exception:  # noqa: BLE001 - any failure of an enabled rule fails the ruleset (422)
                if spoken["enabled"]:
                    raise
                # A disabled rule is skipped completely; it never decides or reports facts.
                when, then, stop = All(()), default, False
            rules.append(Rule(spoken["id"], spoken["priority"], spoken["enabled"], when, then, stop))
        return CompiledRuleset(default, tuple(rules))
