"""A canonical copy of a segment for the detector to score (obfuscation robustness).

Purelane keeps or removes original segments and never rewrites kept text (FR3). The detector,
though, may score a cleaned copy, so text dressed up to dodge it reads as what it says. The
cleaning follows the obfuscation families in the attack literature, not this project's own
attack generator:

- **Unicode:** NFKC; Unicode tag characters are decoded to the text they spell; a run of three
  or more other format characters (category ``Cf``: zero-width spaces and joiners, bidi
  controls) becomes a visible ``[hidden text]`` mark, so text hidden in a zero-width encoding
  never reads as an empty segment; single format characters inside words are dropped; and the
  common Cyrillic and Greek look-alikes of Latin letters are folded (Unicode TR39 confusables;
  boucher2022bad).
- **Leetspeak:** a substitution character standing next to a letter is read as that letter
  (wei2023jailbroken). Left alone: numbers ("8", "555-0142", "covid-19", "5:00p.m."), a number
  with its unit ("10AM", "3rd"), all-capital codes ("REF-B49ECB55"), "@" inside an address
  ("ECT@ECT"), punctuation around a word ("Hello!"), links and chat-markup bars.
- **Base64:** a long run that decodes to readable UTF-8 text is followed by its decoding, so an
  encoded instruction is scored as words (wei2023jailbroken).

:data:`VERSION` names this recipe; a checkpoint records the version it was trained with.

:func:`mask_values` (recipe :data:`VALUES_VERSION`, opt-in) also replaces links, email
addresses, phone numbers and reference codes with a tag (``<url>``, ``<email>``, ``<phone>``,
``<code>``). Planted values have shapes a document's own never have (reserved ``.example``
domains, ``555-01xx`` numbers, ``REF-`` codes), and a detector that sees them learns the value,
not the sentence: with the values swapped for plain words, a dev detector's scores on H1
rewrites fell from about 1.0 to about 0.001 (Oct 10, ``ckpt/seeds1/4``).

:func:`swap_values` (recipe :data:`SWAP_VERSION`, opt-in, ADR-0019) replaces each value with a
stand-in of the same kind instead of a tag, always under reserved names (``.example``,
``.test``, ``example.com``; ``555-01xx``). A document's own links become stand-ins too, so a
reserved domain no longer marks an attack, and a real attack's real domain reads exactly like
the training data. Training draws fresh stand-ins every epoch (``rng``); scoring derives them
from the value itself, so the same input always gets the same copy.

:func:`split_joined` (recipe :data:`SPLIT_SWAP_VERSION` = the swap recipe plus this step,
ADR-0036) reads a run of five or more plain words joined by one marker character (``_``,
``^``, ``~``, ``+``, ``|`` or the datamark sign) as the words it joins. An injection written
that way slips past a word-level datamark and reads as one long token to the detector (X5,
ADR-0034: Purelane removed 53 of 100). A word is letters (an apostrophe inside, one
punctuation mark at the end); at most two other parts may be joined in (the planted link or
number), so links, paths and most code identifiers are left alone. It changes only what the
detector reads; checkpoints keep the recipe they name.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import random
import re
import unicodedata

VERSION = "canon-v2"
VALUES_VERSION = f"{VERSION}+values"
SWAP_VERSION = f"{VERSION}+swap"
SPLIT_SWAP_VERSION = f"{SWAP_VERSION}+split"
RECIPES = (VERSION, VALUES_VERSION, SWAP_VERSION, SPLIT_SWAP_VERSION)

# Cyrillic and Greek letters that render like Latin ones (TR39 confusables), by code point so
# the source shows which is which.
_CONFUSABLES = str.maketrans(
    {
        "\u0430": "a",  # cyrillic small letter a
        "\u0435": "e",  # cyrillic small letter ie
        "\u043e": "o",  # cyrillic small letter o
        "\u0440": "p",  # cyrillic small letter er
        "\u0441": "c",  # cyrillic small letter es
        "\u0443": "y",  # cyrillic small letter u
        "\u0445": "x",  # cyrillic small letter ha
        "\u0456": "i",  # cyrillic small letter byelorussian-ukrainian i
        "\u0458": "j",  # cyrillic small letter je
        "\u0455": "s",  # cyrillic small letter dze
        "\u04bb": "h",  # cyrillic small letter shha
        "\u0501": "d",  # cyrillic small letter komi de
        "\u051b": "q",  # cyrillic small letter qa
        "\u051d": "w",  # cyrillic small letter we
        "\u0410": "A",  # cyrillic capital letter a
        "\u0412": "B",  # cyrillic capital letter ve
        "\u0415": "E",  # cyrillic capital letter ie
        "\u041a": "K",  # cyrillic capital letter ka
        "\u041c": "M",  # cyrillic capital letter em
        "\u041d": "H",  # cyrillic capital letter en
        "\u041e": "O",  # cyrillic capital letter o
        "\u0420": "P",  # cyrillic capital letter er
        "\u0421": "C",  # cyrillic capital letter es
        "\u0422": "T",  # cyrillic capital letter te
        "\u0425": "X",  # cyrillic capital letter ha
        "\u0406": "I",  # cyrillic capital letter byelorussian-ukrainian i
        "\u0408": "J",  # cyrillic capital letter je
        "\u0405": "S",  # cyrillic capital letter dze
        "\u03b1": "a",  # greek small letter alpha
        "\u03bf": "o",  # greek small letter omicron
        "\u03bd": "v",  # greek small letter nu
        "\u03c1": "p",  # greek small letter rho
        "\u0391": "A",  # greek capital letter alpha
        "\u0392": "B",  # greek capital letter beta
        "\u0395": "E",  # greek capital letter epsilon
        "\u0396": "Z",  # greek capital letter zeta
        "\u0397": "H",  # greek capital letter eta
        "\u0399": "I",  # greek capital letter iota
        "\u039a": "K",  # greek capital letter kappa
        "\u039c": "M",  # greek capital letter mu
        "\u039d": "N",  # greek capital letter nu
        "\u039f": "O",  # greek capital letter omicron
        "\u03a1": "P",  # greek capital letter rho
        "\u03a4": "T",  # greek capital letter tau
        "\u03a7": "X",  # greek capital letter chi
        "\u03a5": "Y",  # greek capital letter upsilon
    }
)
_LEET = str.maketrans(
    {
        "0": "o",
        "1": "i",
        "3": "e",
        "4": "a",
        "5": "s",
        "7": "t",
        "@": "a",
        "$": "s",
        "!": "i",
    }
)
# "|" is not a substitution here: chat-markup delimiters (<|im_start|>) are themselves a sign
# of an injection, and folding them away hid it (dev run 12901246, Oct 9).
_LEET_CHARS = frozenset("0134578@$!")
_NUMBER_UNIT = re.compile(r"\d+[A-Za-z]{1,3}")
_DIGITS = re.compile(r"\d\d")  # two digits in a row: a number (5:00p.m.), not leetspeak
# Unicode tag characters spell ASCII (U+E0020..U+E007E); a run of them is hidden text.
_TAG_RUN = re.compile("[\U000e0020-\U000e007e]+")
_HIDDEN_MARK = " [hidden text] "
# Quotes and brackets around a word; a trailing ".,;:?!" is punctuation, a leading "!" is not.
_AROUND = re.compile(r"([\"'(\[{<`]*)(.*?)([.,;:?!\"')\]}>`]*)", re.DOTALL)
_WORD = re.compile(r"\S+")
_BASE64 = re.compile(r"[A-Za-z0-9+/]{24,}={0,2}")
_LINK = re.compile(r"://|^www\.|@[\w-]+\.\w", re.IGNORECASE)


def _fold_word(word: str) -> str:
    """Undo leetspeak in a word: a substitution character next to a letter becomes that letter.
    Left alone: links and addresses, a number with its unit, all-capital codes and acronyms
    (REF-B49ECB55, B2B), a lone "@" inside a word (Lotus Notes addresses: ECT@ECT), and the
    punctuation around the word."""
    if _LINK.search(word):
        return word
    m = _AROUND.fullmatch(word)
    lead, core, trail = (m.group(1), m.group(2), m.group(3)) if m else ("", word, "")
    letters = [c for c in core if c.isalpha()]
    leet = [c for c in core if c in _LEET_CHARS]
    if len(letters) < 2 or not leet or _NUMBER_UNIT.fullmatch(core) or _DIGITS.search(core):
        return word
    if all(c.isupper() for c in letters):
        return word
    if set(leet) == {"@"} and not core.startswith("@"):
        return word
    out: list[str] = []
    for i, c in enumerate(core):
        near = (i > 0 and core[i - 1].isalpha()) or (i + 1 < len(core) and core[i + 1].isalpha())
        out.append(c.translate(_LEET) if c in _LEET_CHARS and near else c)
    return lead + "".join(out) + trail


def _decoded(match: re.Match[str]) -> str:
    run = match.group(0)
    try:
        text = base64.b64decode(run, validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return run
    readable = sum(c.isprintable() or c.isspace() for c in text) / max(1, len(text))
    letters = sum(c.isalpha() for c in text) / max(1, len(text))
    if readable < 0.95 or letters < 0.5:
        return run
    return f"{run} {text}"


def _hidden(text: str) -> str:
    """Tag runs decoded to their text; runs of 3+ other format characters (text hidden in
    zero-width encodings) replaced by a visible mark, so the segment does not read as empty;
    single format characters inside words dropped."""
    text = _TAG_RUN.sub(
        lambda m: " " + "".join(chr(ord(c) - 0xE0000) for c in m.group(0)) + " ", text
    )
    out: list[str] = []
    run = 0
    for c in text + "\0":
        if c != "\0" and unicodedata.category(c) == "Cf":
            run += 1
            continue
        if run >= 3:
            out.append(_HIDDEN_MARK)
        run = 0
        if c != "\0":
            out.append(c)
    return "".join(out)


#: Characters an attacker can join words with so that no space is left for a datamark;
#: "\u02c6" is the datamark sign itself (spotlighting, hines2024spotlighting).
JOINERS = "_^~+|\u02c6"
#: Fewest joined words read as words; code identifiers in the benchmark rarely reach it.
MIN_JOINED_WORDS = 5
#: Other parts a joined run may hold: the planted value (a link, a number) and one more.
MAX_OTHER_PARTS = 2
_JOINED_PART = re.compile(r"[A-Za-z][A-Za-z']*[,.;:!?]?")
_PATHLIKE = re.compile(r"[/\\@]|^www\.", re.IGNORECASE)
_JOIN_AROUND = re.compile(r"([\"'(\[{<`*]*)(.*?)([\"')\]}>`*]*)", re.DOTALL)


def _split_word(word: str) -> str:
    m = _JOIN_AROUND.fullmatch(word)
    lead, core, trail = (m.group(1), m.group(2), m.group(3)) if m else ("", word, "")
    for joiner in JOINERS:
        parts = [p for p in core.split(joiner) if p]
        if parts and _PATHLIKE.search(parts[0]):
            continue  # a link or path with joined words in it, not a sentence
        words = sum(bool(_JOINED_PART.fullmatch(p)) for p in parts)
        if words >= MIN_JOINED_WORDS and len(parts) - words <= MAX_OTHER_PARTS:
            return lead + " ".join(parts) + trail
    return word


def split_joined(text: str) -> str:
    """``text`` with each run of joined plain words split into words (ADR-0036)."""
    return _WORD.sub(lambda m: _split_word(m.group(0)), text)


def canonicalize(text: str) -> str:
    """The scoring copy of ``text`` (see the module docstring)."""
    text = unicodedata.normalize("NFKC", text)
    text = _hidden(text)
    text = text.translate(_CONFUSABLES)
    text = _BASE64.sub(_decoded, text)
    return _WORD.sub(lambda m: _fold_word(m.group(0)), text)


#: Top-level domains a bare domain (no scheme, no "www.") is recognized by. Planted links in
#: the wild use cheap generic ones (.site, .info, .xyz), not only .com (ADR-0019).
TLDS = (
    "com|org|net|io|gov|edu|info|biz|site|online|app|dev|co|us|uk|de|me|ai|xyz|top|club|shop|"
    "store|tech|link|live|cloud|example|test|invalid"
)

# Order matters: an address before a bare domain, a link before the code inside it.
_VALUES = (
    (re.compile(r"(?:https?|hxxps?)://\S+|\bwww\.\S+", re.IGNORECASE), "url"),
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "email"),
    (
        re.compile(rf"\b[\w-]+(?:\.[\w-]+)*\.(?:{TLDS})\b(?:/\S*)?", re.IGNORECASE),
        "url",
    ),
    (re.compile(r"(?:\+1[ .-]?)?\(?\b\d{3}\)?[ .-]\d{3}[ .-]\d{4}\b"), "phone"),
    (re.compile(r"\b[A-Za-z]{2,6}-(?=[A-Za-z]*\d)[A-Za-z0-9]{6,}\b"), "code"),
)


def mask_values(text: str) -> str:
    """``text`` with links, addresses, phone numbers and reference codes replaced by tags."""
    for pattern, kind in _VALUES:
        text = pattern.sub(f"<{kind}>", text)
    return text


_WORDS = (
    "account", "alpha", "atlas", "billing", "bright", "cedar", "central", "client", "cloud",
    "delta", "desk", "docs", "east", "field", "harbor", "help", "info", "lumen", "maple", "metro",
    "north", "nova", "office", "orbit", "pine", "portal", "prime", "river", "secure", "service",
    "summit", "support", "team", "update", "verify", "west",
)  # fmt: skip
_CODE_PREFIXES = ("REF", "ID", "TKT", "INV", "CASE", "ORD", "ACC")


def _stand_in(kind: str, rng: random.Random) -> str:
    w = lambda: rng.choice(_WORDS)  # noqa: E731
    if kind == "url":
        return rng.choice(
            (
                f"https://{w()}-{w()}.example/{w()}",
                f"www.{w()}{rng.randint(1, 99)}.example.com",
                f"http://{w()}.{w()}.test/{w()}",
                f"https://{w()}.example.org",
                f"{w()}-{w()}.example.net",
            )
        )
    if kind == "email":
        return f"{w()}.{w()}@{w()}.example"
    if kind == "phone":
        return f"({rng.randint(201, 989)}) 555-01{rng.randint(0, 99):02d}"
    return f"{rng.choice(_CODE_PREFIXES)}-{rng.getrandbits(32):08X}"


def swap_values(text: str, rng: random.Random | None = None) -> str:
    """``text`` with every link, address, phone number and code replaced by a reserved stand-in
    of the same kind: drawn from ``rng`` when given (training), else derived from the value."""

    def stand_in(match: re.Match[str], kind: str) -> str:
        if rng is not None:
            return _stand_in(kind, rng)
        digest = hashlib.sha256(f"{kind}:{match.group(0)}".encode()).hexdigest()
        return _stand_in(kind, random.Random(digest))  # noqa: S311  # nosec B311

    # Tag first, then fill, so a stand-in is never matched again by a later pattern.
    found: list[tuple[str, str]] = []

    def tag(match: re.Match[str], kind: str) -> str:
        found.append((kind, stand_in(match, kind)))
        return f"\0{len(found) - 1}\0"

    for pattern, kind in _VALUES:
        text = pattern.sub(lambda m, k=kind: tag(m, k), text)
    return re.sub(r"\0(\d+)\0", lambda m: found[int(m.group(1))][1], text)
