# ADR-0009: Gate 0 compute: no CARC GPU account yet, Kaggle-first fallback

- **Status:** Superseded by [ADR-0014](0014-carc-only-compute.md) (CARC allocation active Oct 6)
- **Date:** 2026-10-04

## Context

Gate 0 (Sun Oct 4) requires one debug GPU job on CARC to succeed, **or** the Kaggle fallback
to be declared (PLAN §18). The week-0 check (PLAN §14) on Oct 4 found:

- The CARC portal lists the project "our project" (`<account>`)
  with one allocation, **ProjectStorage2 for USC classes** (`/project2/<account>`, shared by
  the class); no compute allocation is listed.
- Logging in to Discovery works (via CARC OnDemand), but `myaccount` prints
  **"No cluster accounts found"**, so no Slurm account can submit GPU jobs.
- The reviewer was contacted on Oct 4 about a class compute allocation.

PLAN §19 already names this risk ("No CARC account by Oct 5") and its pivot: Kaggle/Colab for
vLLM, G1 only and oracle mode only for M1 if capacity is short.

## Decision

1. **Gate 0 declares the Kaggle fallback.** GPU work runs as private Kaggle script kernels,
   pushed with the Kaggle CLI (`infra/kaggle/`): a private dataset carries the chat requests,
   `infra/gen/chat.py` and the hashed `gen.lock`; the kernel rebuilds that exact environment
   and writes `chat_responses.jsonl` and `run_meta.json`. No notebooks produce numbers.
2. **Precision and platform are recorded and never mixed.** On a Kaggle L4 runs are bf16 (as
   PLAN §5 specifies); on T4 x2 (no bf16) they are fp16 across both GPUs. `run_meta.json`
   records GPU, dtype, tensor-parallel size and vLLM version, and a reported table uses one
   platform and one precision (PLAN §5).
3. **Capacity:** about 30 GPU-hours a week per Kaggle account; six members give headroom over
   PLAN's ~57 GPU-hour total. Usage is checked weekly, as SUs would have been.
4. **CARC stays in use for storage** (the shared `/project2` directory, under 20 GB for the
   group) and moves back to GPU work if a compute allocation arrives.

## Consequences

- PLAN §19's pivot applies if Kaggle capacity runs short before M1: G1 only, oracle mode only.
- Gated models (Llama 3.1, Prompt Guard 2) need each member's Hugging Face token as a Kaggle
  secret (`HF_TOKEN`), attached to the kernel once in the Kaggle editor.
- Kaggle's L4 is not available to us (Oct 5 follow-up), so Kaggle runs are T4 x2 and the M1
  tables are fp16 throughout and say so.

## Follow-up (Oct 4, CARC guides)

CARC's allocation guide lists a **"Class"** Discovery compute allocation (600,000 SU, free),
requested by "faculty teaching classes"; the project currently holds only the class storage
allocation. Students and reviewers cannot add it, so the request to the reviewer is specifically for the
project owner to request the Class compute allocation for project `<account>`, and then to add
each student to that allocation (Allocation Detail -> Add Users); access usually works within
one business day (`docs/carc_reference.md`). CARC's paid
Topanga AI service is excluded by the $0 rule.

## Follow-up (Oct 5, D on Kaggle)

D (Gemma 4 31B) cannot run on Kaggle's free GPUs with our pinned vLLM 0.30.0:

- bf16 31B needs about 62 GB; 2xT4 has 32 GB. Google's quantization-aware-trained 4-bit build
  (`gemma-4-31B-it-qat-w4a16-ct@52f3f65`, about 17 GB) loads on 2xT4, and vLLM's Marlin 4-bit
  kernel runs there.
- Attention does not: Gemma 4's global layers have 512-wide heads, and every vLLM attention
  kernel tried needs 96 KB of shared memory per block, against the T4's 64 KB. The Triton
  backend (default), FlexAttention, and the Triton backend with prefill tiles capped at 16
  tokens all failed at engine start-up with the same 96 KB requirement. FlashInfer is disabled
  on the T4 (SM75) in this vLLM.
- An `NvidiaL4` kernel ran on CPU without a GPU: Kaggle ignored the shape, so the L4 is not
  available to us and `infra/kaggle/prepare.py` no longer offers it.

Smaller Gemma 4 models do not help: `gemma-4-12B-it` and `gemma-4-26B-A4B-it` also have
512-wide global heads (configs checked Oct 5). Gemma 3 (128-wide heads) is the only Gemma
generation that vLLM can run on a T4; it is gated (the Gemma license must be accepted on Hugging
Face by the account holder), and Gemma 3 27B in bf16 (about 54 GB) would also need a 4-bit build
to fit 2xT4.

Generators (Qwen3/Llama, 128-wide heads) are not affected: the Qwen3-4B smoke run passed on
2xT4. The D steps (labeling, QA, paraphrases) need either a CARC A100/L40S/A40, or a D that
fits a T4, which changes ADR-0003's lineup and needs its own ADR.

## Open items

- The reviewer's answer on a class compute allocation; on a yes, rerun the PLAN §14 week-0 check and
  record the outcome here.
