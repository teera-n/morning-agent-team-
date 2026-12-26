def filter_toxic_memory(records, baseline_passed):
    if baseline_passed:
        return []
    return [r for r in records if r.get('success', False)]

def curate_record(task_id, solution, success):
    return {'task_id': task_id, 'solution': solution, 'success': success}

def retrieve_memory(records, baseline_passed):
    valid_recs = filter_toxic_memory(records, baseline_passed)
    return valid_recs[-1] if valid_recs else None

