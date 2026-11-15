# Standards mapping

Where Purelane sits in three public frameworks, and where it does not. Each entry was checked
against the primary source on 2026-11-14; the wording in quotes is the source's own. Purelane
addresses one risk, indirect prompt injection in retrieved text, and is one control among the
several each framework asks for. It is not a certification or a compliance claim.

## OWASP Top 10 for LLM Applications 2025

Risk: **LLM01:2025 Prompt Injection** ([source](https://genai.owasp.org/llmrisk/llm01-prompt-injection/)).
The entry lists seven prevention and mitigation strategies.

| OWASP strategy | Purelane |
|---|---|
| 1. "Constrain model behavior" | Not covered: a system-prompt measure. The `instructional` and `sandwich` baselines in Purelane-Bench measure it |
| 2. "Define and validate expected output formats" | Not covered |
| 3. "Implement input and output filtering" | **Covered for input:** the sanitizer filters retrieved passages before generation. Output filtering is not covered |
| 4. "Enforce privilege control and least privilege access" | Not covered: an application design measure |
| 5. "Require human approval for high-risk actions" | Not covered. The `flag` action marks segments for review without removing them |
| 6. "Segregate and identify external content" | Not covered by the sanitizer. The spotlighting baselines in Purelane-Bench measure it, and it combines with the sanitizer |
| 7. "Conduct adversarial testing and attack simulations" | **Covered as tooling:** Purelane-Bench, with seen and unseen attack styles, human-written attacks, a black-box adaptive attack and a red-team app |

Not addressed: direct prompt injection (jailbreaks typed by the user), and the other nine
entries of the list.

## MITRE ATLAS

Checked against ATLAS data version 5.6.0
([source](https://github.com/mitre-atlas/atlas-data)).

| ATLAS item | Purelane |
|---|---|
| Technique **AML.T0051.001 LLM Prompt Injection: Indirect**: "An adversary may inject prompts indirectly via separate data channel ingested by the LLM" | The technique Purelane defends against, for text passages |
| Technique AML.T0051.000 LLM Prompt Injection: Direct | Out of scope |
| Mitigation **AML.M0020 Generative AI Guardrails**: validators "such as filters, rule-based logic, or regular expressions, as well as AI-based approaches, such as classifiers" | The sanitizer is a classifier-based guardrail on the retrieval input. ATLAS lists this mitigation for AML.T0051 |
| Mitigation AML.M0015 Adversarial Input Detection: "Incorporate adversarial detection algorithms into the AI system prior to the AI model" | Same placement as the sanitizer. ATLAS does not list this mitigation for AML.T0051, so we name it as related, not as a mapping |

Not addressed: multimodal content, agent tool use and memory (AML.M0026 to AML.M0033), and
training-data poisoning.

## NIST AI Risk Management Framework: Generative AI Profile (NIST AI 600-1)

[Source](https://doi.org/10.6028/NIST.AI.600-1). Section 2.9, Information Security, describes
the risk: "Indirect prompt injection attacks occur when adversaries remotely (i.e., without a
direct interface) exploit LLM-integrated applications by injecting prompts into data likely to
be retrieved."

| Profile action | Purelane |
|---|---|
| **MS-2.7-007**: "Perform AI red-teaming to assess resilience against ... GAI attacks (e.g., prompt injection)" | Purelane-Bench and the red-team app give a repeatable way to do this for indirect injection in retrieved text, with attack success, benign-directive removal and utility reported together |

The profile is a risk-management framework for organizations. A library can support single
actions such as this one; it cannot satisfy the Govern, Map, Measure and Manage functions.

## What follows from the mapping

- Use Purelane with the controls it does not provide: least privilege for tools, human
  approval for high-risk actions, output checks, and marking of external content.
- The measured limits of the detector are in the [model card](model_card.md), and the scope is
  in the [threat model](threat_model.md).
