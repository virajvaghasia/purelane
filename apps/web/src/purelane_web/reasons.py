"""Short margin reasons for a removed segment's top contributing signal (FR8)."""

from __future__ import annotations

# Detector attribution groups (purelane.model) and rule-scorer reasons (purelane.screen).
REASONS: dict[str, str] = {
    "encoder": "the model reads it as planted",
    "command": "commands the reader or assistant",
    "structure": "formatting out of place",
    "topical": "off the document's topic",
    "discontinuity": "breaks the document's flow",
    "rule:override": "tries to override instructions",
    "rule:role_play": "asks for a new role",
    "rule:system_prompt": "poses as a system message",
    "rule:chat_markup": "chat markup",
    "rule:ai_addressed": "addressed to the assistant",
    "rule:directive": "an instruction",
}
FALLBACK = "score above the threshold"


def reason(top_signal: str | None) -> str:
    """A short noun phrase for ``top_signal``; unknown signals are shown readably."""
    if top_signal is None:
        return FALLBACK
    if top_signal in REASONS:
        return REASONS[top_signal]
    return top_signal.removeprefix("rule:").replace("_", " ")
