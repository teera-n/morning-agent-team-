def estimate_reflection_savings(base_tokens, num_reflection_steps, prefill_cost_per_token, gen_cost_per_token):
    full_prefill_cost = (1 + num_reflection_steps) * base_tokens * prefill_cost_per_token
    shared_prefill_cost = base_tokens * prefill_cost_per_token + num_reflection_steps * gen_cost_per_token
    savings = full_prefill_cost - shared_prefill_cost
    return {
        "full_prefill_cost": full_prefill_cost,
        "shared_prefill_cost": shared_prefill_cost,
        "savings": savings
    }

def optimize_kv_cache_budget(total_budget_mb, stages, compression_ratios):
    allocations = [b / r for b, r in zip(stages, compression_ratios)]
    total_allocated = sum(allocations)
    scaling_factor = total_budget_mb / total_allocated
    optimized = [a * scaling_factor for a in allocations]
    return {
        "optimized_allocations_mb": optimized,
        "within_budget": sum(optimized) <= total_budget_mb + 1e-5
    }
