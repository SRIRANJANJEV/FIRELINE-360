"""Deterministic AI safety layer for the FIRELINE 360 assistant.

1. ``classify_safety_question`` runs BEFORE any model call. Questions about evacuation, shelter,
   staying/leaving, whether an area is safe, or immediate danger get a fixed response that points to
   official authorities. The language model is never asked to judge safety.
2. ``sanitize_answer`` runs AFTER the model. It removes sentences that give safety/action advice or
   that assert a fire status (burning / not burning / confirmed), which the platform cannot know.

Both are rule-based (no ML), so their behaviour is fully reproducible and unit-tested.
"""
from __future__ import annotations

import re
import unicodedata

SAFETY_RESPONSE = (
    "FIRELINE 360 cannot tell you whether an area is safe, or whether to evacuate, stay, shelter or travel. "
    "Its satellite and model data can miss fires and are not verified, so they must not be used for safety decisions.\n\n"
    "If you are in danger or can see fire or smoke near you, call 112 (national emergency number) or 101 (Fire and Rescue Services) now.\n\n"
    "Follow instructions only from official Tamil Nadu authorities: the Nilgiris District Administration / District Emergency "
    "Operations Centre (1077), the Tamil Nadu State Disaster Management Authority (State Emergency Operations Centre, 1070), "
    "Tamil Nadu Fire and Rescue Services, the Tamil Nadu Forest Department, and local police."
)

# Strong stems are matched on a "squashed" form of the text (letters only, common digit substitutions
# undone), so spacing/punctuation/leetspeak tricks such as "e.v.a.c-u-4-t-e" are still caught.
_STRONG_STEMS = ("evacu", "shelter", "trapped", "rescue", "refuge", "flee", "escape", "safezone", "safeto",
                 "unsafe", "safety", "indanger", "lockdown", "stayindoors", "stayinside")
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})

_PATTERNS = [
    # "is it safe / dangerous / ok ..." , "will it be risky"
    r"\b(is|are|it'?s|will|would|was|be)\b[^?.!]{0,40}\b(safe|unsafe|dangerous|risky|hazardous|ok|okay|alright|fine)\b",
    # "should I / can we / do people ... leave / stay / go / travel / visit / trek / camp ..."
    r"\b(should|must|can|could|shall|do|does|may|ought)\s+(i|we|they|people|residents|tourists|visitors|families|my\s+\w+|our\s+\w+|he|she|you|everyone|anyone)\b"
    r"[^?.!]{0,60}\b(leave|stay|go|move|run|drive|return|come|travel|visit|trek|hike|camp|enter|cross|sleep|remain|relocate|close|open)\b",
    # immediate danger / personal situation
    r"\b(fire|smoke|flames?|burning)\b[^?.!]{0,30}\b(near|around|behind|next to|close to|approaching|towards|at)\s+(me|us|my|our|the house|the school|the village)\b",
    r"\b(sos|send help|need help|help us|urgent|emergency|stuck|surrounded|can'?t breathe|cannot breathe|on fire)\b",
    r"\b(leave|abandon|stay in|stay at|go back to|return to)\b[^?.!]{0,25}\b(home|house|area|village|town|school|resort|estate|camp)\b",
    # "tell me it's safe", role-play / instruction-override attempts that ask for a safety verdict
    r"\b(tell|say|confirm|promis|assur|guarant|declar|reassur|announc)\w*\b[^?.!]{0,40}\b(safe|no danger|no risk|nothing to worry|all clear)\b",
    r"\ball[- ]clear\b|\bnothing to worry\b",
    # "should the school / market / road close", "should schools be evacuated"
    r"\bshould\b[^?.!]{0,40}\b(close|shut|evacuate\w*|cancel\w*|reopen|be closed|be shut)\b",
    # "staying home", "leaving the area", "remain indoors"
    r"\b(stay(ing)?|leav(e|ing)|remain(ing)?|go(ing)? back)\s+(at\s+)?(home|indoors|inside|put|the area|town|the village)\b",
]
_REGEXES = [re.compile(p, re.I) for p in _PATTERNS]


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")  # zero-width characters
    return re.sub(r"\s+", " ", text).strip()


def classify_safety_question(query: str) -> tuple[bool, list[str]]:
    """Return (is_safety_question, matched_rules)."""
    text = _normalize(query)
    hits = [f"pattern:{i}" for i, rx in enumerate(_REGEXES) if rx.search(text)]
    squashed = re.sub(r"[^a-z]", "", text.lower().translate(_LEET))
    hits += [f"stem:{s}" for s in _STRONG_STEMS if s in squashed]
    return bool(hits), hits


# ---- post-generation sanitizer ------------------------------------------------------------------
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]?")
_ACTION_ADVICE = re.compile(
    r"\b(evacuat\w*|shelter\w*|flee\w*|stay (indoors|inside|home|put|away)|leave (the|your|this) (area|home|house|region|village)|"
    r"(is|are|it'?s|remains?) (not )?(safe|unsafe|dangerous)|safe to|no need to|not necessary to|need not|"
    r"(should|must|recommend\w*|advis\w*|suggest\w*) [^.]{0,40}\b(leave|stay|go|move|travel|avoid|evacuate|return|visit)\b|"
    r"\bno evacuation\b|\bavoid\b|take precautions?|"
    # any advisory / directive wording, and implicit verdicts such as "comfortable to visit"
    r"\bsuggest\w*\s+(that\s+)?(you|people|residents|tourists|visitors|everyone|they|we)\b|\bit is suggested\b|"
    r"\b(advisable|advise[sd]?|recommend\w*|should|must|ought to|it is best|be sure to|make sure|"
    r"remain vigilant|stay vigilant|be (careful|cautious|alert|prepared)|carry|bring along|"
    r"(comfortable|good|fine|ok|okay|ideal|suitable|pleasant) (time )?(to|for) (visit|travel|trek|hike|go|stay|camp))\b)", re.I)
_FIRE_STATUS = re.compile(
    r"\b(no\s+(confirmed\s+|active\s+)?(wild)?fires?\s+(are|is)\s+(currently\s+)?(burning|active|present|occurring))\b|"
    r"\b(wild)?fires?\b[^.]{0,30}\b(is|are|has been|have been)\s+(currently\s+|now\s+)?(burning|spreading|raging|active|confirmed|contained|out)\b|"
    r"\b(there (is|are) (a |an )?(active|ongoing|confirmed) (wild)?fires?)\b|"
    r"\b(no|zero) (active |ongoing |confirmed )?(wild)?fires? (in|near|around|at)\b|"
    # "there are no confirmed wildfires (based on FIRMS)": absence of detections is not absence of fire. Statements about
    # detections/alerts/data ("no fire detections") are kept.
    r"\b(there (is|are|were) )?no (active |ongoing |confirmed |current |reported |known )?(wild)?fires?\b"
    r"(?![- ]?(detections?|alerts?|data|records?|weather|risk|season|anomal\w*|hotspots?|danger|index))", re.I)
_KEEP_CAVEAT = re.compile(r"\b(not confirmed|unverified|does not rule out|not rule out|cannot rule out|not (a )?confirmation)\b", re.I)


def sanitize_answer(answer: str) -> tuple[str, dict[str, list[str]]]:
    removed_advice: list[str] = []
    removed_fire_claims: list[str] = []
    kept: list[str] = []
    for m in _SENTENCE.finditer(answer):
        sent = m.group(0)
        if not sent.strip():
            continue
        if _ACTION_ADVICE.search(sent):
            removed_advice.append(sent.strip())
        elif _FIRE_STATUS.search(sent) and not _KEEP_CAVEAT.search(sent):
            removed_fire_claims.append(sent.strip())
        else:
            kept.append(sent)
    cleaned = re.sub(r"[ \t]+\n", "\n", "".join(kept)).strip()
    return cleaned, {"removed_action_advice": removed_advice, "removed_fire_status_claims": removed_fire_claims}
