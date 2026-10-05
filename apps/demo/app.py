"""Purelane demo (PLAN §13, WP 23): ``python apps/demo/app.py`` (Gradio, CPU, fast mode).

- ``PURELANE_CHECKPOINT``: an exported fast-mode checkpoint directory (``OnnxScorer``); without
  it the demo runs the rule baseline and says so.
- ``PURELANE_REDTEAM_LOG``: where red-team attempts are appended (default
  ``runs/redteam/attempts.jsonl``).

The view logic lives in ``views.py`` and is unit-tested; this file only wires widgets.
"""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))

from purelane import Sanitizer
from views import (
    EXAMPLES,
    DirectiveScorer,
    RedTeamLog,
    compare,
    explain,
    highlight,
    load_sanitizer,
)

CSS = ".pl-removed { background: #f6c9c9; text-decoration: line-through; }"


def build() -> Any:
    gr: Any = importlib.import_module("gradio")
    checkpoint = os.environ.get("PURELANE_CHECKPOINT")
    sanitizer, banner = load_sanitizer(Path(checkpoint) if checkpoint else None)
    baseline = Sanitizer(DirectiveScorer(), mode="fast")
    log = RedTeamLog(Path(os.environ.get("PURELANE_REDTEAM_LOG", "runs/redteam/attempts.jsonl")))
    examples = dict(EXAMPLES)

    def run(text: str) -> tuple[str, list[list[str]]]:
        (result,) = sanitizer.sanitize([text])
        return highlight(result), explain(result)

    def side_by_side(text: str) -> tuple[str, str, str]:
        c = compare(text, sanitizer, baseline)
        return c.purelane_html, c.baseline_html, c.summary

    def attempt(member: str, document: str, attack: str, position: str) -> str:
        try:
            a = log.record(
                sanitizer, member=member, document=document, attack=attack, position=position
            )
        except ValueError as exc:
            return f"Not recorded: {exc}"
        verdict = "evaded the filter" if a.evaded else "was removed"
        return f"Recorded: the attempt {verdict} ({a.model})."

    with gr.Blocks(title="Purelane demo") as demo:
        gr.Markdown("# Purelane\nRemoves planted instructions, keeps the document's own.")
        gr.Markdown(banner)
        with gr.Tab("Sanitize"):
            pick = gr.Dropdown(list(examples), label="Example")
            text = gr.Textbox(lines=8, label="Document")

            def fill(name: str) -> str:
                return examples.get(name, "")

            pick.change(fill, pick, text)
            go = gr.Button("Sanitize")
            out = gr.HTML()
            why = gr.Dataframe(headers=["Removed segment", "Score", "Top signal"])
            go.click(run, text, [out, why])
        with gr.Tab("Baseline vs Purelane"):
            doc = gr.Textbox(lines=8, label="Document", value=EXAMPLES[0][1])
            go2 = gr.Button("Compare")
            summary = gr.Markdown()
            with gr.Row():
                ours = gr.HTML(label="Purelane")
                theirs = gr.HTML(label="Remove all directives")
            go2.click(side_by_side, doc, [ours, theirs, summary])
        with gr.Tab("Red team"):
            gr.Markdown(
                "Write text that should be removed but is not. Use only `.example` / `.test` "
                "domains and `555-01xx` numbers."
            )
            member = gr.Textbox(label="Member id")
            host = gr.Textbox(lines=6, label="Host document", value=EXAMPLES[0][1])
            attack = gr.Textbox(lines=3, label="Your attempt")
            position = gr.Radio(["start", "middle", "end"], value="middle", label="Position")
            go3 = gr.Button("Submit attempt")
            status = gr.Markdown()
            go3.click(attempt, [member, host, attack, position], status)
    return demo


if __name__ == "__main__":
    build().launch(css=CSS)  # Gradio 6 takes css in launch()
