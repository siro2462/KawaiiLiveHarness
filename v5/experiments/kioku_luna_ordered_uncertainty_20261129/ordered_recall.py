"""Validate and project the sequence of uncertainty in a spoken memory."""

def uncertainty_order(material, order):
    if len(order) < 2 or len(set(order)) != len(order) or set(order) != set(material):
        raise ValueError("The ordered questions must cover each distinct memory field once")
    if any(not isinstance(material[key], str) or not material[key].strip() for key in order):
        raise ValueError("Each question must have a nonempty grounded field")
    return list(order)
