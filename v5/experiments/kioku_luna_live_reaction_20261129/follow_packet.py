"""Construct the next prompt from a committed first utterance."""

def follow_packet(plan, case, prior, committed):
    spec = plan["cases"][case]
    if spec["type"] != "revise" or not isinstance(committed, str) or not committed.strip():
        raise ValueError("A next turn requires a committed first utterance")
    return {
        "task": plan["following_task"],
        "common_previous": prior,
        "直前の実発話": committed,
        "memory": {"first": spec["first"], "later": spec["next"]},
        "guard": spec["guard"],
    }
