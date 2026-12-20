# 3F AI R&D Lab — 2026-12-20
- **Status:** UNVERIFIED (3/3)
- **Lab Pick:** Ask Twice: Bidirectional Cross-Encoder Scoring for Faithfulness Evaluation (http://arxiv.org/abs/2612.29410v1)
- **Core Mechanism:** Implements a bidirectional cross-encoder scoring mechanism to verify whether generated claims are genuinely supported by cited text sources, moving beyond naive lexical matching.
- **Verification:** Failed attempt 3/3: [exec] Sandbox failed (exit=1) | Traceback (most recent call last):
  File "/var/folders/rg/py17kr5506z0w7_dnp00brlc0000gn/T/f3_sandbox_h4u3

## Tech & AI Radar
- **[Paper]** What Your Policy Cannot See: Robot Data Curation via Observability Estimation — Introduces FOCUS, an information-theoretic framework to quantify observability in robot demonstrations, moving data curation beyond simple success/failure labeling. (http://arxiv.org/abs/2612.29411v1) `[OK]`
- **[Paper]** Ask Twice: Bidirectional Cross-Encoder Scoring for Faithfulness Evaluation — Tackles the critical attribution and citation faithfulness problem in LLM generation using bidirectional cross-encoder scoring. (http://arxiv.org/abs/2612.29410v1) `[OK]`
- **[Paper]** Curse of Corpus: Do Models Reason Beyond Counting and Composition? — Exposes evaluation flaws in process reward models, showing that standard metrics can reward structural heuristics rather than actual logical reasoning. (http://arxiv.org/abs/2612.29403v1) `[OK]`
- **[Paper]** CRISP: Validity Criteria for Intervention-Based Chain-of-Thought Faithfulness — Provides rigorous validity criteria for intervention-based chain-of-thought faithfulness, testing whether model reasoning traces actually drive the final outputs. (http://arxiv.org/abs/2612.29399v1) `[OK]`

## Builder Notes
### 03 BUILDER: Bidirectional Faithfulness Evaluation

Implemented a lightweight pure-Python prototype for bidirectional cross-encoder scoring to evaluate LLM generation faithfulness against source texts without forbidden imports. Includes robust assertions for ranking and checking support.
