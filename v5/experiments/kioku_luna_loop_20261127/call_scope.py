"""Validate a generator's declared memory against the current call's scope."""


def outside_call(allowed_ids, declared_ids):
    """Return sorted out-of-scope IDs from a well-formed declaration."""
    if not isinstance(declared_ids, list) or not all(
        isinstance(atom_id, str) and atom_id for atom_id in declared_ids
    ):
        raise ValueError("Declared memory IDs must be a list of nonempty strings")
    declared = set(declared_ids)
    if len(declared) != len(declared_ids):
        raise ValueError("Declared memory IDs must be unique")
    return sorted(declared.difference(allowed_ids))
