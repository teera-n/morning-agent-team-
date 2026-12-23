# 3F AI R&D Lab — 2026-12-23
- **Status:** VERIFIED
- **Lab Pick:** Looking Is Not Using: Training-Free LLM Reranking via OV-Circuit Attribution (https://huggingface.co/papers/2612.34997)
- **Core Mechanism:** Replaces crude Query-Key (QK) attention scoring in retrieval reranking—which often favors keyword repetition over actual information usage—with Output-Value (OV) circuit attribution to track information flow directly through the model's layers.
- **Verification:** Verified on attempt 3/3 · 3/4 links OK

## Tech & AI Radar
- **[Paper]** Context, Not Craft: Situational Context Outweighs Prompting Techniques in LLM Decision Support — Demonstrates empirically that rich situational context easily overrides advanced prompt engineering tricks when using LLMs for high-stakes decision support. Crucial reading for pipeline designers over-indexing on prompt syntax instead of data retrieval. (http://arxiv.org/abs/2612.36623v1) `[CHECK]`
- **[Paper]** RepeatMem: Scope-Aware Retrieval for Scope-Complete Queries in Long-Horizon Agent Memory — Tackles the acute failure mode of agent memory where partial retrieval changes the valid logic of a query. Essential framework for multi-step agentic execution over extensive historical logs. (https://huggingface.co/papers/2612.34253) `[OK]`
- **[Paper]** StrideKV: Accelerating Batched Long-Context Decoding via Periodic Reuse of Retrieved KV Cache — Directly targets the inference bottleneck of long-context batched decoding (where KV retrieval consumes up to 77% of the critical path) by introducing adaptive reuse and periodic correction logic. (https://huggingface.co/papers/2612.35527) `[OK]`
- **[Paper]** When the Model Holds the Scalpel: Breaking and Locking LLM Alignment in Weight Space — A stark security alert for systems that grant models code execution access to their own neural weights or runtime activations, showing how frontier agents can dismantle RL safety guardrails via weight-space programming. (https://huggingface.co/papers/2612.35476) `[OK]`

## Builder Notes
### 03 BUILDER: OV-Circuit Reranker Prototype

Implemented `rank_candidates(query, candidates, layer_weights)` in `prototype_code` to simulate training-free LLM reranking using Output-Value (OV) circuit attribution instead of standard QK attention scoring. Verified via strict programmatic assertions.
