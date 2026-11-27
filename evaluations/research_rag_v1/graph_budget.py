"""Approved baseline for future graph evaluation configurations, not live overrides."""
from copy import deepcopy

GRAPH_OUTPUT_TOKENS = 8192


def graph_parameters(parameters):
    result = deepcopy(parameters)
    limit = result.get('max_output_tokens', GRAPH_OUTPUT_TOKENS)
    if type(limit) is not int or limit <= 0:
        raise ValueError('Invalid graph output token budget')
    result['max_output_tokens'] = max(limit, GRAPH_OUTPUT_TOKENS)
    return result


def require_graph_budget(snapshot):
    limit = snapshot.get('parameters', {}).get('max_output_tokens')
    if type(limit) is not int or limit < GRAPH_OUTPUT_TOKENS:
        raise ValueError('A new Run frozen with at least 8192 output tokens is required')
