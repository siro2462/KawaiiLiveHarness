"""Run the approved selector live. Evidence is attached only after the walk."""
from collections import defaultdict
from contextlib import closing
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'analysis'))
from build import DB, check, ro, sha
from flow_input import export
from flow_select import Graph

SEED = 20261213


def retrieve(path):
    # Both paths are chosen by the server, not supplied by a browser.
    initial = sha(path)
    graph, lookup, _ = export(path=path)
    route = Graph(graph).walk('graph', SEED)
    check(sorted(k for k, _, repeat in route if not repeat) == sorted(lookup),
          'Missing or duplicate elements')

    # The selector never receives original row numbers, speech order or quotes.
    with closing(ro(path)) as db:
        records = {r['element_id']: r for r in db.execute("""
            SELECT m.element_id, m.label, m.kind, a.attribute_id, a.label AS attribute,
                   t.topic_id, t.label AS topic, c.episode_id, e.title
            FROM memory_elements m
            JOIN attributes a USING (attribute_id)
            JOIN topics t USING (topic_id)
            JOIN element_context c USING (element_id)
            JOIN episodes e USING (episode_id)""")}
        check(set(records) == set(lookup.values()), 'Incomplete element context')
        evidence = defaultdict(list)
        for eid, line, quote in db.execute("""
            SELECT element_id, line_no, quote FROM element_evidence
            ORDER BY line_no, start_char, end_char"""):
            evidence[eid].append(dict(line=line, quote=quote))

    topics = []
    visited = set()
    for step, (key, why, repeat) in enumerate(route, 1):
        eid = lookup[key]
        r = records[eid]
        tid, aid = r['topic_id'], r['attribute_id']
        # Group only adjacent steps so returns never move up the list.
        if not topics or topics[-1]['id'] != tid:
            reason = '帰還' if tid in visited else ('出発点' if not topics else '新しい話題')
            topics.append(dict(id=tid, label=r['topic'], reason=reason, attributes=[]))
            visited.add(tid)
        attrs = topics[-1]['attributes']
        if not attrs or (attrs[-1]['id'], attrs[-1]['episode']) != (aid, r['episode_id']):
            attrs.append(dict(id=aid, label=r['attribute'], episode=r['episode_id'],
                              reason=r['title'], elements=[]))
        attrs[-1]['elements'].append(dict(id=eid, label=r['label'], kind=r['kind'],
                                          evidence=evidence[eid], step=step,
                                          reason=why, repeat=repeat))
    check(sha(path) == initial, 'Kioku changed during retrieval')
    return dict(mode='graph', seed=SEED, topics=topics)


if __name__ == '__main__':
    print(json.dumps(retrieve(Path(sys.argv[1]).resolve()), ensure_ascii=False))
