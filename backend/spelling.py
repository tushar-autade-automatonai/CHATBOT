"""Forgiving input: fixes misspelt network / command words before a question is routed.

Only words that are close to a known domain word are changed. Substation, feeder and DTC names, NINs, codes and
numbers are never touched (names are matched fuzzily later by network.resolve).
"""
import difflib
import re

from . import network as net

VOCAB = sorted(set("""
substation substations station feeder feeders transformer transformers distribution pole poles line lines
connection connections connected connectivity outgoing incoming disconnected unconnected isolated orphan orphans
encroachment vegetation tree trees endpoint endpoints junction junctions bridge bridges duplicate duplicates
history modification modifications undo redo latitude longitude change move update correct missing attribute
attributes validation validate compare previous version network proximity building buildings road roads anomaly
anomalies suspicious location locations distance safety configured show find count total check identify upstream
downstream path trace consumer underground cable cables hierarchy diagram section sections break breaks critical
report health quality score export overhead voltage capacity division circle multiple between which where list
display highlight summary point points coordinates position positions mapping assign assigned record records
analysis analyse analyze delete remove condition number numbers details information status cross span spans
gps boundary boundaries overlapping overlap suggestion suggestions correction corrections nearest near within
feeding branch branching critical highest lowest maximum minimum average how many show all every each whole
entire database""".split()))
_VSET = set(VOCAB)
PHRASES = [(re.compile(r"\bcut[- ]?pints?\b|\bcutpoints?\b", re.I), "cut points"),
           (re.compile(r"\bend[- ]pints?\b", re.I), "endpoints"),
           (re.compile(r"\bsub[- ]?stn\b", re.I), "substation"),
           (re.compile(r"\bd\.?t\.?c\b", re.I), "DTC")]
WORD = re.compile(r"(?<![\w/#.-])([A-Za-z]{5,})(?![\w/#.-])")       # plain words only: never parts of NINs / codes


def _name_tokens():
    toks = set()
    for kind in ("substation", "feeder", "dtc"):
        for r in net._names(kind):
            toks.update(net._norm(r["name"]))
    return toks


def correct(message: str):
    """Returns (corrected_message, [(wrong, right), ...])."""
    text = message
    for rx, rep in PHRASES:
        text = rx.sub(rep, text)
    names = None
    fixes = []

    def fix(m):
        nonlocal names
        w = m.group(1)
        lw = w.lower()
        if lw in _VSET:
            return w
        if names is None:
            names = _name_tokens()
        if lw in names:                      # part of a substation / feeder / DTC name: leave it
            return w
        best = difflib.get_close_matches(lw, VOCAB, n=1, cutoff=0.84)
        if not best:
            return w
        fixes.append((w, best[0]))
        return best[0]

    text = WORD.sub(fix, text)
    return text, fixes
