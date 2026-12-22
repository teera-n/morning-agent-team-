def simulate_stridekv_decoding(queries, threshold=1.0):
    if not queries:
        return {"fetches": 0, "reuses": 0, "fetch_steps": []}
    
    fetches = 0
    reuses = 0
    fetch_steps = []
    current_working_set_anchor = queries[0]
    
    fetches += 1
    fetch_steps.append(0)
    
    for idx, q in enumerate(queries[1:], start=1):
        diff = abs(q - current_working_set_anchor)
        if diff > threshold:
            fetches += 1
            fetch_steps.append(idx)
            current_working_set_anchor = q
        else:
            reuses += 1
            
    return {
        "fetches": fetches,
        "reuses": reuses,
        "fetch_steps": fetch_steps
    }

