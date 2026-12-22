def amnesic_orchestrate(steps, token_budget):
    state = {'proofs': [], 'tokens_used': 0}
    for step in steps:
        if state['tokens_used'] + step.get('cost', 10) > token_budget:
            # Amnesic handoff: clear working context, retain structured proofs
            state['proofs'] = [p for p in state['proofs'] if p.get('verified', False)]
            state['tokens_used'] = 0
        state['proofs'].append({
            'lemma': step.get('lemma', 'base'),
            'verified': step.get('verified', True),
            'cost': step.get('cost', 10)
        })
        state['tokens_used'] += step.get('cost', 10)
    return state

def score_amnesic_run(run_result):
    verified_count = len([p for p in run_result.get('proofs', []) if p.get('verified')])
    return verified_count * 10

