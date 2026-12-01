"""Select a Surface view and speaking intent independently for a comparison."""

from copy import deepcopy

from .transition_trial import first_request


def _check_fragments(value):
    if isinstance(value, str) and value.strip():
        return
    if isinstance(value, dict) and value and all(isinstance(key, str) and key.strip() for key in value):
        children = value.values()
    elif isinstance(value, list) and value:
        children = value
    else:
        raise ValueError("Expected nonempty named experience fragments")
    for child in children:
        _check_fragments(child)


def project_input(base, *, fragments=None, task=None):
    """Keep fact IDs, provenance, history, moves and the reply format."""
    packet = deepcopy(base)
    if fragments is not None:
        if set(fragments) != set(base["memory"]):
            raise ValueError("Fragments must cover exactly the active fact IDs")
        for fact_id, values in fragments.items():
            if not isinstance(values, dict):
                raise ValueError("Each fact needs named fragments")
            _check_fragments(values)
            fact = packet["memory"][fact_id]
            del fact["text"]
            fact["experience_fragments"] = deepcopy(values)
    if task is not None:
        if not isinstance(task, str) or not task.strip():
            raise ValueError("Task must be a nonempty instruction")
        packet["task"] = task
    return first_request(packet, "current", {})
