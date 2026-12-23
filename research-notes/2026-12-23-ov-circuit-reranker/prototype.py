def rank_candidates(query, candidates, layer_weights):
    scored = []
    for c in candidates:
        score = 0.0
        for w_idx, w in enumerate(layer_weights):
            overlap = len(set(query.lower().split()) & set(c.lower().split()))
            base_score = float(overlap) / float(max(len(query.split()), 1))
            score += base_score * float(w)
        scored.append((c, score))
    sorted_cands = sorted(scored, key=lambda x: x[1], reverse=True)
    return [item[0] for item in sorted_cands]
