def compress_activations(hidden_states, bottleneck_dim=2):
    # Simulate compression of hidden states to a bottleneck representation
    compressed = []
    for row in hidden_states:
        # Simple deterministic reduction
        reduced = [sum(row[i::bottleneck_dim]) / max(1, len(row[i::bottleneck_dim])) for i in range(bottleneck_dim)]
        compressed.append(reduced)
    return compressed

def score_safety_batch(compressed_states, questions):
    # Score multiple yes/no safety questions against compressed representations
    scores = {}
    for q_idx, q in enumerate(questions):
        q_scores = []
        for state in compressed_states:
            # Simple scoring metric based on state magnitudes
            score = sum(state) / (1.0 + abs(q_idx - sum(state)))
            q_scores.append(score)
        scores[q] = q_scores
    return scores

