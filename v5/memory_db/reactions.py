"""Optional speaking cues from explicit associations in a single fictional revision."""
import hashlib
from collections import defaultdict

from .normalize import CATEGORIES, REACTION_TIMES
from .projection import content_hash
from .selector_adapter import _eligible


def _grounded_atoms(sample):
    revision = sample["provenance"]["revision_id"]
    document = sample["raw_document"]
    if content_hash(document) != sample["provenance"]["content_sha256"]:
        raise ValueError("Reaction source document does not match the selected revision")
    sources = {row["role"]: row for row in sample["sources"] if row["revision_id"] == revision}
    source = sources.get("input")
    if not source:
        return {}
    raw_hash = source["metadata"]["raw_sha256"]
    input_ref = f"{source['source_id']}@{raw_hash}"
    locations = {item["ID"]: (item, f"{input_ref}#/記憶/{category}/{index}")
                 for category in CATEGORIES
                 for index, item in enumerate(document["記憶"][category])}
    original = sources.get("original_evidence")
    refs = {}
    for node in sample["nodes"]:
        item, location = locations.get(node["local_id"], (None, None))
        if (not item or node.get("revision_id") != revision or item != node["sidecar"]["attributes"]
                or node["content"] != item["内容"] or node["origin"] != item.get("由来", "創作設定")):
            continue
        if node["origin"] in ("創作設定", "創作補完"):
            refs[node["id"]] = [location]
        elif node["origin"] == "元記憶" and original and original["metadata"] == document.get("元DB"):
            meta = original["metadata"]
            body = meta.get("episode", "")
            sha = hashlib.sha256(body.encode("utf-8")).hexdigest()
            if sha != meta.get("episode_sha256"):
                continue
            offsets = []
            for evidence in node["evidence"]:
                if evidence["source_id"] != original["source_id"] or evidence["role"] != "original_evidence":
                    continue
                quote = evidence["quote"]
                start = body.find(quote) if quote and quote in item.get("原文根拠", []) else -1
                if start >= 0 and body.find(quote, start + 1) < 0:
                    offsets.append(f"{original['source_id']}@{sha}#chars={start}:{start + len(quote)}")
            if offsets:
                refs[node["id"]] = [location, *offsets]
    return refs


def project_reactions(sample, operations):
    """Keep CPU order and assign each grounded reaction to its first eligible event."""
    provenance = sample["provenance"]
    if provenance["world_scope"] != "fictional":
        return []
    refs = _grounded_atoms(sample)
    nodes, _ = _eligible(sample)
    by = {n["id"]: n for n in nodes if n["id"] in refs}
    edges = defaultdict(list)
    for edge in sample["edges"]:
        if (edge.get("revision_id") == provenance["revision_id"]
                and edge.get("origin") in ("explicit_json_reference", "explicit_typed_json_relation")
                and edge["relation"] in ("reaction", "appraisal") and edge["dst"] in by):
            edges[edge["src"]].append(edge)
    required = {op["memory_id"] for op in operations}
    seen, assigned, result = set(), set(), []
    for index, op in enumerate(operations, 1):
        event = op["memory_id"]
        seen.add(event)
        if (event not in by or by[event]["kind"] != "F"
                or by[event]["original_epistemic"] in ("counterfactual", "speaker_expectation")
                or by[event]["execution_status"] in ("hypothetical", "planned", "desired")):
            continue
        for edge in edges[event]:
            key = edge["dst"]
            node = by[key]
            epistemic = node["original_epistemic"]
            if (key in assigned or epistemic not in ("speaker_reaction", "speaker_desire", "speaker_evaluation")
                    or node["original_kind"] not in ("R", "W", "T")
                    or node["execution_status"] in ("hypothetical", "planned")
                    or not set(node["requires"]).issubset(seen)):
                continue
            attributes = node["sidecar"]["attributes"]
            time = attributes.get("reaction_time") or "unknown"
            if time not in REACTION_TIMES:
                continue
            relation_ref = f"{provenance['revision_id']}#atom_links/{edge['link_id']}"
            cue = dict(reaction_id=key, event_fact_id=event, move_id=f"op{index}", time=time,
                       source_refs=list(dict.fromkeys([*refs[event], *refs[key], relation_ref])))
            if key not in required:
                cue.update(meaning=node["content"], standpoint=attributes.get("standpoint", "speaker"),
                           qualifiers=[v for v in (epistemic, node["execution_status"], attributes.get("確かさ"),
                                                   attributes.get("状態"), attributes.get("いつの望み・期待か"))
                                       if v])
                if "knowledge_basis" in attributes:
                    cue["knowledge_basis"] = attributes["knowledge_basis"]
            assigned.add(key)
            result.append(cue)
    return result
