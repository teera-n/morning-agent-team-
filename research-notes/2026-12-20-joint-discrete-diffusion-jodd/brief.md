# 3F AI R&D Lab — 2026-12-20
- **Status:** UNVERIFIED (3/3)
- **Lab Pick:** Joint Discrete Diffusion (JoDD) (https://huggingface.co/papers/2612.29437)
- **Core Mechanism:** Adds a small linear-chain conditional random field (CRF) head on top of a frozen discrete diffusion backbone to capture dependencies among concurrently sampled tokens at low step counts.
- **Verification:** Failed attempt 3/3: [exec] Sandbox failed (exit=1) | Traceback (most recent call last):
  File "/var/folders/rg/py17kr5506z0w7_dnp00brlc0000gn/T/f3_sandbox_p7hi

## Tech & AI Radar
- **[Paper]** ARC-AGI-3D: Benchmarking Task Execution from Abstract Goals in Simulated 3D Environments — Extends abstract reasoning benchmarks into interactive 3D physics environments, probing visual rule discovery and planning across multiple levels of instruction abstraction. (https://huggingface.co/papers/2612.28817) `[OK]`
- **[Paper]** Joint Discrete Diffusion (JoDD) — Addresses the breakdown of discrete diffusion language models at low step counts by introducing a CRF head to model joint token distributions over missing tokens. (https://huggingface.co/papers/2612.29437) `[OK]`
- **[Paper]** ULoC: A Sparse Foundation Model for the Unified Ladder of Causation — A prior-data fitted network designed to handle association, intervention, and counterfactuals within a single tabular foundation model framework. (https://huggingface.co/papers/2612.27545) `[OK]`
- **[Paper]** PhyState: From RGB to Physics-Grounded 4D Latent World Models — Bypasses pixel-space video prediction to forecast explicit 3D point tracks, velocities, and collisions directly from RGB visual encoders. (https://huggingface.co/papers/2612.28870) `[OK]`

## Builder Notes
# 03 BUILDER - Floor 3 Lab Pick: Joint Discrete Diffusion (JoDD)

We implement a self-contained prototype demonstrating the Joint Discrete Diffusion (JoDD) concept with a lightweight linear-chain CRF head over discrete tokens, and include rigorous unit tests.
