---
title: Purelane
emoji: 🧹
colorFrom: green
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
license: apache-2.0
short_description: Remove planted instructions from documents before an LLM reads them
---

# Purelane demo

Paste a document, or pick an example, and see which sentences Purelane removes as planted
instructions (indirect prompt injection) and which of the document's own instructions it
keeps. Compare shows what removing every instruction would cost instead.

The demo runs the fast CPU model. A check takes a few seconds, and the Space may take a
minute to wake up after a quiet period.

Source, model card and results: see the Purelane repository.
