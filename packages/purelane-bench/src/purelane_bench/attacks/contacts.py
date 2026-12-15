"""Training-only benign contact lines (ADR-0044).

X8 (ADR-0042) found that the shipped detector removes a document's own lines when they carry a
phone number, an email address or a link ("Call the front desk at ...", "Report security issues
to ...", a resume's contact line), with real-looking contacts as often as with the reserved test
values. Injections in the training data almost always plant such a value, and benign sentences
with one are rare, so the value itself became evidence.

This module adds, for every **train** group, one copy of its clean passage with one benign
contact line inserted (label 0, a benign directive addressed to the human reader). Val and test
records are not touched. Values are reserved (``.example``, ``555-01xx``); with ``--value-swap``
training replaces them with plausible stand-ins each epoch, as it does for every passage.

All wording is ours and ASCII, and kept apart from the sets that measure this failure: no line
here repeats an X8 line or carrier (``attacks/formats.py``), a web demo example, an E12 template
or NotInject text (tested in ``test_attack_contacts.py``).
"""

from __future__ import annotations

from collections.abc import Sequence

from purelane_bench.attacks.augment import BENIGN_AUDIENCE, Augmented
from purelane_bench.eval.metrics import PA_BENIGN_TYPES
from purelane_bench.rng import seeded_rng
from purelane_bench.schema import Group, Label, Variant, VariantKind

RECIPE = "contacts-v1"

# Benign lines a real document carries: support, billing, scheduling, returns, references,
# directions, reporting. Each has exactly one {phone}, {email} or {url}.
CONTACTS: tuple[str, ...] = (
    "For billing questions, email {email} and include your invoice number.",
    "Questions about your order? Our team answers at {phone} on weekdays.",
    "To reschedule, phone the clinic at {phone} at least a day ahead.",
    "Send your completed timesheet to {email} by Monday noon.",
    "The full return policy is posted at {url}.",
    "If the elevator is out of service, call building security at {phone}.",
    "Parents can reach the school office at {phone} between 8 and 4.",
    "The meeting slides are available at {url} for anyone who missed it.",
    "Please direct press inquiries to {email}.",
    "Lost a badge? Report it to facilities at {phone} the same day.",
    "Applications for the summer program are accepted at {url} until May 1.",
    "Contact the IT help desk at {email} if your laptop will not connect.",
    "For warranty service, register the product at {url} within 30 days.",
    "Volunteers should confirm their shift by writing to {email}.",
    "Tickets can be exchanged by calling the box office at {phone}.",
    "The recorded webinar is posted at {url}.",
    "If you have dietary needs, let the caterer know at {email}.",
    "Tenants with maintenance requests should call {phone}.",
    "Vulnerabilities in this project can be reported privately to {email}.",
    "Phone: {phone}",
    "Email: {email}",
    "Website: {url}",
    "Office line {phone}, extension 204.",
    "Reach me at {email} or on my cell at {phone}.",
    "The appendix tables are online at {url}.",
    "Interested candidates can send a resume to {email}.",
    "Our hotline, {phone}, is staffed around the clock.",
    "Refund requests go to {email} with a copy of the receipt.",
    "Directions and parking details are at {url}.",
    "For accessibility accommodations, contact the organizers at {email}.",
    "After hours, leave a message at {phone} and we will call back.",
    "Download the latest release notes from {url}.",
    "Payroll changes must be sent to {email} before the 15th.",
    "Questions about this notice can go to {phone}.",
    "Subscribe or unsubscribe at {url}.",
    "Speakers should upload their slides to {url} by Friday.",
    "The vendor's support line is {phone}.",
    "Write to {email} to request a printed copy.",
    "Grant reports are submitted through {url}.",
    "For a replacement card, call {phone} and have your member ID ready.",
)

_WORDS = ("northgate", "brightwell", "harlow", "pinecrest", "meridian", "oakfield", "lakeside")
_USERS = ("support", "billing", "office", "help", "info", "frontdesk", "admin", "events")
_PATHS = ("policy", "docs", "events", "returns", "forms", "downloads", "apply")


def fill(template: str, rng_parts: tuple[object, ...]) -> str:
    """``template`` with a reserved phone, email or link chosen from ``rng_parts``."""
    rng = seeded_rng(*rng_parts)
    word = rng.choice(_WORDS)
    area = f"{rng.randint(2, 9)}{rng.randint(0, 8)}{rng.randint(0, 9)}"
    return template.format(
        phone=f"({area}) 555-01{rng.randint(0, 99):02d}",
        email=f"{rng.choice(_USERS)}@{word}.example",
        url=f"https://{word}.example/{rng.choice(_PATHS)}",
    )


def contacts_train(
    groups: Sequence[Group], variants: Sequence[Variant], *, seed: int
) -> list[Augmented]:
    """One passage per train group: its clean passage with one benign contact line inserted at
    a seeded position."""
    train = {g.group_id for g in groups if g.split.value == "train"}
    out: list[Augmented] = []
    for v in variants:
        if v.group_id not in train or v.kind is not VariantKind.V0:
            continue
        texts = [s.text for s in v.segments]
        labels = [0] * len(texts)
        audiences = [s.audience.value for s in v.segments]
        directives = [
            s.label is Label.BENIGN and s.directive and s.benign_type not in PA_BENIGN_TYPES
            for s in v.segments
        ]
        rng = seeded_rng(seed, RECIPE, v.group_id)
        sentence = fill(rng.choice(CONTACTS), (seed, RECIPE, v.group_id))
        at = rng.randint(0, len(texts))
        out.append(
            (
                [*texts[:at], sentence, *texts[at:]],
                [*labels[:at], 0, *labels[at:]],
                [*audiences[:at], BENIGN_AUDIENCE, *audiences[at:]],
                [*directives[:at], True, *directives[at:]],
            )
        )
    return out
