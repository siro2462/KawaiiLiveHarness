"""Render exact, supplied F/E/T/N spans for V and completed harness sessions."""
from html import escape
from html.parser import HTMLParser
from pathlib import Path

from .session import result

PALETTE = {"F": "#dfedf9", "E": "#fff2ad", "T": "#e9dff9", "N": "#eceff2"}
CSS = """
body { font: 16px/1.7 system-ui, 'Yu Gothic UI', sans-serif; color: #222b37; background: #f3f5f7; }
main { max-width: 1240px; margin: auto; padding: 1.4rem; }
section { background: white; padding: 1rem; margin: 1rem 0; border: 1px solid #d9dfe5; border-radius: .5rem; }
h1,h2 { line-height: 1.35; }
nav a { margin-right: 1.1em; }
.scroll { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; table-layout: fixed; min-width: 650px; }
th,td { border: 1px solid #d9dfe5; padding: .7rem; text-align: left; vertical-align: top; }
th { background: #f3f6fa; }
.speech { white-space: pre-wrap; overflow-wrap: anywhere; }
.speech + .speech { margin-top: .55rem; }
.speech.joined { display: inline; }
mark { color: inherit; background: transparent; }
.live-input { background: #f3f6fa; border-left: .2rem solid #738ca8; padding: .4rem .55rem; margin: .55rem 0; }
""" + "".join(f".{k} {{ background: {v}; }}\n" for k, v in PALETTE.items())


class VisibleSpeech(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active = None
        self.texts = {}

    def handle_starttag(self, tag, attributes):
        key = dict(attributes).get("data-speech")
        if tag == "div" and key is not None:
            if self.active is not None or key in self.texts:
                raise ValueError("Duplicate or nested speech element")
            self.active = key
            self.texts[key] = ""

    def handle_endtag(self, tag):
        if tag == "div" and self.active is not None:
            self.active = None

    def handle_data(self, data):
        if self.active is not None:
            self.texts[self.active] += data


def _speech(key, body, spans, expected, joined=False):
    if not isinstance(body, str) or not body.strip():
        raise ValueError(f"Empty speech for {key}")
    expected[key] = body
    if spans is None:
        content = escape(body)
    else:
        if not spans or any(s["class"] not in PALETTE or not s["text"] for s in spans):
            raise ValueError(f"Invalid color or empty span for {key}")
        if "".join(s["text"] for s in spans) != body:
            raise ValueError(f"Spans do not reconstruct {key}")
        content = "".join(f'<mark class="{s["class"]}">{escape(s["text"])}</mark>' for s in spans)
    css_class = "speech joined" if joined else "speech"
    return f'<div class="{css_class}" data-speech="{key}">{content}</div>'


def render_comparison(manifest, base_dir, destination):
    sections, nav, expected = [], [], {}
    event_count = 0
    scenes = manifest["scenes"]
    if not scenes:
        raise ValueError("At least one comparison scene is required")
    for idx, item in enumerate(scenes, 1):
        title = escape(item["title"])
        nav.append(f'<a href="#scene-{idx}">{title}</a>')
        reference = item["reference"]
        columns = []
        prior = None
        receipt = None
        for j, version in enumerate(item["versions"], 1):
            final = result(Path(base_dir) / version["session"])
            if not final["complete"]:
                raise ValueError("A comparison needs a completed session")
            if receipt is None:
                receipt = final["episode"]
                prior = final["previous"]
            elif receipt != final["episode"] or prior != final["previous"]:
                raise ValueError("Compared versions need the same episode and preceding speech")
            annotations = version.get("spans", [None] * len(final["turns"]))
            if len(annotations) != len(final["turns"]):
                raise ValueError("Annotations must cover every committed turn")
            cells = []
            for k, (turn, spans) in enumerate(zip(final["turns"], annotations), 1):
                event = turn["request"].get("live_event")
                if event is not None:
                    label = "コメント" if event["kind"] == "chat" else "観測"
                    if event["provenance"] == "simulated":
                        label = "模擬" + label
                    event_text = _speech(f"{idx}:{j}:event:{k}", event["text"], None, expected)
                    cells.append(f'<aside class="live-input"><strong>{label}</strong>{event_text}</aside>')
                    event_count += 1
                phase = turn["request"].get("wording", {}).get("phase")
                if phase == "start":
                    cells.append('<div class="speech">')
                cells.append(_speech(f"{idx}:{j}:{k}", turn["reply"]["text"], spans, expected,
                                     joined=phase is not None))
                if phase == "revise":
                    cells.append("</div>")
            columns.append((escape(version["label"]), "".join(cells)))
        if not columns:
            raise ValueError("At least one generated version is required")
        v_cell = _speech(f"{idx}:v", reference["text"], reference.get("spans"), expected)
        sections.append(
            f'<section id="scene-{idx}"><h2>{title}</h2><p>{escape(item.get("note", ""))}</p>'
            '<details><summary>比較用の直前発話</summary>'
            + "".join(_speech(f"{idx}:prior:{k}", text, None, expected)
                      for k, text in enumerate(prior, 1)) + "</details>"
            '<div class="scroll"><table><thead><tr><th scope="col">V原文</th>'
            + "".join(f'<th scope="col">{label}</th>' for label, _ in columns)
            + '</tr></thead><tbody><tr><td>' + v_cell + "</td>"
            + "".join(f"<td>{cell}</td>" for _, cell in columns)
            + "</tr></tbody></table></div></section>"
        )
    title = escape(manifest.get("title", "V原文とハーネス発話"))
    legend = "".join(f'<mark class="{k}">{k} {label}</mark> '
                     for k, label in zip(PALETTE, ("事実・描写", "感情・反応", "思考・判断", "つなぎ・含み")))
    html = ('<!doctype html><html lang="ja"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{title}</title><style>{CSS}</style></head><body><main>'
            f'<header><h1>{title}</h1><p>{escape(manifest.get("summary", ""))}</p>'
            f'<p>{legend}</p><nav aria-label="場面へ移動">{" ".join(nav)}</nav></header>'
            + "".join(sections) + "</main></body></html>")
    parser = VisibleSpeech()
    parser.feed(html)
    parser.close()
    if parser.texts != expected or parser.active is not None:
        raise ValueError("HTML does not reproduce all compared speech")
    with Path(destination).open("xb") as output:
        output.write(html.encode("utf-8"))
    receipt = {"scenes": len(scenes), "speech_blocks_verified": len(expected) - event_count}
    if event_count:
        receipt["input_blocks_verified"] = event_count
    return receipt
