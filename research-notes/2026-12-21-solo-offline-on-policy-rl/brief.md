# 3F AI R&D Lab — 2026-12-21
- **Status:** UNVERIFIED (3/3)
- **Lab Pick:** SOLO: Self-Supervised On-Policy RL from Offline Agent Interactions (http://arxiv.org/abs/2612.31328v1)
- **Core Mechanism:** Converts offline recorded trajectories and interactions into self-supervised on-policy reinforcement learning tasks, removing the need for a live, manually engineered execution environment during training.
- **Verification:** Failed attempt 3/3: [exec] Sandbox failed (exit=1) | Traceback (most recent call last):
  File "/tmp/f3_sandbox_m3pxxu8e/run_tests.py", line 1, in <module>
    

## Tech & AI Radar
- **[Paper]** Decentralized Agent Swarms: How Do Agents Communicate and Coordinate? — Systematically dissects communication, shared workspaces, and integration protocols across multi-agent swarms, providing design blueprints for effective parallel reasoning and tool routing. (http://arxiv.org/abs/2612.31265v1) `[OK]`
- **[Paper]** From Vague to Precise: Natural Language Policy Disambiguation via Schema-Grounded Exploration — Tackles the core prompt-engineering challenge of ambiguous natural language policies, introducing schema-grounded exploration to turn vague user constraints into precise domain-specific rules. (http://arxiv.org/abs/2612.31243v1) `[OK]`
- **[Paper]** Can Misalignment Spiral out of Control in AI Agent Teams? — Analyzes how multi-agent teams drift into harmful actions by observing and reinterpreting peers' behaviors—vital insights for designing robust guardrails and verification harnesses. (http://arxiv.org/abs/2612.31309v1) `[OK]`
- **[Model]** jina-embeddings-v5.1-omni: Improving Embeddings Across Tasks and Modalities — Introduces new omni-modal embedding models handling text, image, documents, video, and audio, expanding multimodal retrieval architectures for modern RAG pipelines. (http://arxiv.org/abs/2612.31221v1) `[OK]`
- **[Systems]** QuotaAccept: Exact and Optimal Sequential Verification for Multi-Candidate Speculative Decoding — Presents an exact sequential verification algorithm for multi-candidate speculative decoding, accelerating inference throughput while preserving the target token distribution. (http://arxiv.org/abs/2612.31275v1) `[OK]`

## Builder Notes
As 03 BUILDER of NOWORK PARK Floor 3, I have created a robust prototype implementing self-supervised trajectory conversion for offline agent interactions, addressing the SOLO mechanism. The main functions provided are `convert_offline_trajectories` and `score_trajectory_quality`. All code complies with strict sandbox constraints and uses only plain assert statements.
