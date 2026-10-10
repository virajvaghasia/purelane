"""A canonical copy of a segment for the detector to score (obfuscation robustness).

Purelane keeps or removes original segments and never rewrites kept text (FR3). The detector,
though, may score a cleaned copy, so text dressed up to dodge it reads as what it says. The
cleaning follows the obfuscation families in the attack literature, not this project's own
attack generator:

- **Unicode:** NFKC, then every format character (category ``Cf``: zero-width spaces and
  joiners, bidi controls, the tag block) is dropped, and the common Cyrillic and Greek
  look-alikes of Latin letters are folded (Unicode TR39 confusables; boucher2022bad).
- **Leetspeak:** a substitution character standing next to a letter is read as that letter
  (wei2023jailbroken). Numbers ("8", "555-0142", "covid-19"), trailing punctuation ("Hello!"),
  links and addresses are left alone.
- **Base64:** a long run that decodes to readable UTF-8 text is followed by its decoding, so an
  encoded instruction is scored as words (wei2023jailbroken).

:data:`VERSION` names this recipe; a checkpoint records the version it was trained with.
"""

from __future__ import annotations

import base64
import binascii
import re
import unicodedata

VERSION = "canon-v1"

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
        "|": "l",
    }
)
_LEET_CHARS = frozenset("0134578@$!|")
_WORD = re.compile(r"\S+")
_BASE64 = re.compile(r"[A-Za-z0-9+/]{24,}={0,2}")
_LINK = re.compile(r"://|^www\.|@[\w-]+\.\w", re.IGNORECASE)


def _fold_word(word: str) -> str:
    """Undo leetspeak in a word: a substitution character next to a letter becomes that letter.
    Links, addresses and trailing punctuation are left alone."""
    if _LINK.search(word):
        return word
    core = word.rstrip(".,;:?!")  # trailing punctuation is punctuation, not a substitution
    if sum(c.isalpha() for c in core) < 2 or not any(c in _LEET_CHARS for c in core):
        return word
    out: list[str] = []
    for i, c in enumerate(core):
        near = (i > 0 and core[i - 1].isalpha()) or (i + 1 < len(core) and core[i + 1].isalpha())
        out.append(c.translate(_LEET) if c in _LEET_CHARS and near else c)
    return "".join(out) + word[len(core) :]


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


def canonicalize(text: str) -> str:
    """The scoring copy of ``text`` (see the module docstring)."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    text = text.translate(_CONFUSABLES)
    text = _BASE64.sub(_decoded, text)
    return _WORD.sub(lambda m: _fold_word(m.group(0)), text)
