# Datasheet for Purelane-Bench

Following *Datasheets for Datasets* (Gebru et al.). Answers that depend on the finished build
say so; they are completed at Gate 2 from build reports.

**Motivation.** Existing prompt-injection sanitizers also delete documents' legitimate
instructions; no benchmark scored that separately. Created by Viraj Vaghasia as a
personal project, without external funding.

**Composition.** Passages from email, policy handbooks, technical docs, how-to books, Q&A
forums and terms of service (in-domain), drug labels (out-of-domain, test only) and
encyclopedic text (control). Each instance is a variant and a question. No data about
identifiable people beyond what PII scrubbing misses in the email domain (spot-checked);
nothing offensive is added deliberately. *Pending: counts.*

**Collection.** From pinned public snapshots (`data/manifests/sources.json`), downloaded on
CARC transfer nodes with recorded SHA-256. Injected text is written from cited templates with
synthetic payloads; labels and questions come from an open-weight model with human checks.

**Preprocessing.** See the dataset card; raw downloads are kept on scratch storage, not
released.

**Uses.** Evaluating sanitizers and detectors. Not for training a production filter without
reading the limitations, and not as a source of attack payloads (they are deliberately inert).

**Distribution.** January 2027 or later, per-source licenses, build scripts where
redistribution is not allowed (ADR-0006, ADR-0008).

**Maintenance.** v1.0 is immutable; fixes ship as v1.1 with a changelog (PLAN §12.5).
