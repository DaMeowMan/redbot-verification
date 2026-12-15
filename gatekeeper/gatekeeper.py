import logging
import random
import re
import time
from typing import List, Optional, Tuple

import discord
from redbot.core import Config, commands
from redbot.core.bot import Red
from redbot.core.commands import Cog

log = logging.getLogger("red.gatekeeper")

# Lesbian flag colours, picked at random for each embed
PALETTE = [0xD52D00, 0xEF7627, 0xFF9A56, 0xD162A4, 0xB55690, 0xA30262]
SPARKLES = ["🐾", "🌸", "🎀", "💖", "🧡", "🤍", "💗", "✨"]

WAITING_TITLES = ["🐾 Hold up, cutie!", "🎀 One sec, sweetheart!", "🌸 Almost in!", "✨ Paws right there!"]
WELCOME_TITLES = ["💖 You're in!", "🐾 Welcome to the den!", "🌸 Come on in, cutie!", "🎀 Approved!"]
WELCOME_LINES = [
    "{member} just padded into the den! Say hi and be soft with them 🐾",
    "Everybody wave at {member}, they made it in! 💖",
    "{member} is officially one of us now. Gay rights, soft paws, and comfy vibes await 🌸",
    "A new cutie has arrived: {member}! Make some room on the couch 🎀",
]

# --------------------------------------------------------------- yes / no reading

POS_RE = re.compile(
    r"^(y+e+s+|y+e+a+h*|y+e+p+|y+u+p+|y+a+s+|y+e+|y+a+|y|ok+a*y*|sure|fine|allow(ed)?|accept(ed)?|approv(e|ed)|"
    r"definitely|absolutely|ofc)$"
)
NEG_RE = re.compile(
    r"^(n+o+|n+o+p+e+|n+a+h+|n+a+w+|nuh+|n|den(y|ied)|reject(ed)?|decline(d)?|kick(ed)?|d(o)?n'?t|never|nay|"
    r"refuse(d)?|not)$"
)
POS_PHRASES = [
    "let them in", "let her in", "let him in", "let em in", "let 'em in", "go ahead", "of course", "why not",
    "sounds good", "hell yes", "hell yeah", "for sure", "do it", "all good", "they're good", "theyre good",
]
POS_EMOJI = ("✅", "👍", "☑️", "✔️")
NEG_EMOJI = ("❌", "👎", "🚫", "✖️", "💔")


def classify(text: str) -> Optional[str]:
    """Read a reply as "yes", "no", "both" (mixed signals) or None (not an answer)."""
    lowered = text.lower()
    phrase_hit = False
    for phrase in POS_PHRASES:
        if phrase in lowered:
            phrase_hit = True
            lowered = lowered.replace(phrase, " ")
    tokens = re.findall(r"[a-z']+", lowered)
    word_pos = any(POS_RE.match(t) for t in tokens) or any(e in text for e in POS_EMOJI)
    neg = any(NEG_RE.match(t) for t in tokens) or any(e in text for e in NEG_EMOJI)
    if neg and word_pos:
        return "both"
    if neg:
        return "no"  # a negative wins over phrases like "let them in" ("don't let them in")
    if word_pos or phrase_hit:
        return "yes"
    return None
