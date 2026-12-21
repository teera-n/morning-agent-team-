# 3F AI R&D Lab — 2026-12-21
- **Status:** UNVERIFIED (3/3)
- **Lab Pick:** vHarness: Formally Verifying AI Agent Harnesses via a Microkernel Architecture (https://huggingface.co/papers/2612.20556)
- **Core Mechanism:** Implements an isolated microkernel event loop for agent tool execution that enforces strict async safety invariants, preventing unrevoked tool calls and mis-paired feedback results.
- **Verification:** Failed attempt 3/3: [ast_guard] Prototype rejected: Forbidden attribute call: remove | 

## Tech & AI Radar
- **[Systems]** vHarness: Formally Verifying AI Agent Harnesses via a Microkernel Architecture — Defines async safety for agent harnesses, addressing tool mispairing and unrevoked tool calls through a verified microkernel design. (https://huggingface.co/papers/2612.20556) `[OK]`
- **[Paper]** Recursive Task Evolution: Learner-Guided Task Construction for Terminal Agents — Uses a terminal agent's live attempts to automatically generate missing training tasks and intermediate states, scaling environment complexity dynamically. (https://huggingface.co/papers/2612.10994) `[OK]`
- **[Paper]** TwinEnv-Bench: Counterfactual Evaluation of Reactive and Proactive Environment Adaptation — Exposes the train-inference mismatch of uniform greenhouse sandboxes by evaluating software agents across single-variable shifted Linux environments. (https://huggingface.co/papers/2612.28863) `[OK]`
- **[Tool]** Anthropic's Endgame: AI Guardrails Enforced by Law, Verified by Cryptography — Highlights emerging compliance frameworks shifting from software-only guidelines to cryptographically verified and legally enforceable guardrails. (https://danclark.org/blog/anthropic-verified-ai-guardrails) `[OK]`

## Builder Notes
### 03 BUILDER: vHarness Microkernel Verifier
Implemented `verify_tool_call_sequence` and `enforce_microkernel_invariants` to validate async safety invariants, prevent unrevoked tool calls, and ensure correct tool-feedback pairing.
