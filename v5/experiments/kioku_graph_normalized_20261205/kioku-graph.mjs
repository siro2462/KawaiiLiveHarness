const MAX_LABEL_CHARS = 18;
const GRID = 18;
const PLACEMENT_RADIUS = 620;

function box(node, isCore) {
  const radius = isCore ? 28 : 22;
  let labelWidth = 0;
  for (const ch of node.label) labelWidth += ch.codePointAt(0) > 255 ? 15 : 8;
  const halfLabel = labelWidth / 2 + 4;
  const label = { left:node.x-halfLabel,right:node.x+halfLabel,top:node.y+radius+6,bottom:node.y+radius+27 };
  return { x:node.x,y:node.y,radius:radius+6,label,
    left:Math.min(node.x-radius-12,label.left),right:Math.max(node.x+radius+12,label.right),
    top:node.y-radius-12,bottom:label.bottom };
}

function circleTouchesLabel(circle, label) {
  const x = Math.max(label.left,Math.min(circle.x,label.right));
  const y = Math.max(label.top,Math.min(circle.y,label.bottom));
  return Math.hypot(circle.x-x,circle.y-y) < circle.radius;
}

function overlaps(a, b) {
  if (a.left >= b.right || b.left >= a.right || a.top >= b.bottom || b.top >= a.bottom) return false;
  const labelA = a.label;
  const labelB = b.label;
  return Math.hypot(a.x-b.x,a.y-b.y) < a.radius+b.radius
    || (labelA.left < labelB.right && labelB.left < labelA.right && labelA.top < labelB.bottom && labelB.top < labelA.bottom)
    || circleTouchesLabel(a,labelB) || circleTouchesLabel(b,labelA);
}

function place(node, isCore, near, goal, occupied, bounds) {
  let best;
  let bestCost = Infinity;
  for (let dy = -PLACEMENT_RADIUS; dy <= PLACEMENT_RADIUS; dy += GRID) {
    for (let dx = -PLACEMENT_RADIUS; dx <= PLACEMENT_RADIUS; dx += GRID) {
      const x = Math.round(near.x + dx);
      const y = Math.round(near.y + dy);
      const distance = Math.hypot(dx, dy);
      if (distance > PLACEMENT_RADIUS) continue;
      const cost = Math.hypot(x-goal.x,y-goal.y) + distance * 0.24;
      if (cost >= bestCost) continue;
      const candidate = { ...node,x,y };
      const region = box(candidate,isCore);
      if (region.left < bounds.x+12 || region.top < bounds.y+12) continue;
      if (occupied.some((item) => overlaps(item,region))) continue;
      best = candidate;
      bestCost = cost;
    }
  }
  if (!best) throw new Error('No open graph position near ' + node.label);
  occupied.push(box(best,isCore));
  return best;
}

function extendBounds(original, regions) {
  const right = Math.max(original.x+original.w,...regions.map((b) => b.right+36));
  const bottom = Math.max(original.y+original.h,...regions.map((b) => b.bottom+36));
  return { ...original, w:right-original.x, h:bottom-original.y };
}

function compactLabel(label) {
  const chars = Array.from(label);
  return chars.length > MAX_LABEL_CHARS ? chars.slice(0,MAX_LABEL_CHARS-1).join('')+'…' : label;
}

function spanKey(hit) {
  return JSON.stringify([hit.id,hit.line,hit.offset,hit.keyword]);
}

export function integrateKiokuGraph(base, catalog, layout = {}) {
  const cores = { ...base.cores };
  const attrs = Object.fromEntries(Object.entries(base.attrs).map(([id,node]) =>
    [id,{ ...node,bridge:[...node.bridge] }]
  ));
  const bounds = base.bounds ?? { x:0,y:0,w:1600,h:1550 };
  const occupied = [
    ...Object.values(cores).map((item) => box(item,true)),
    ...Object.values(attrs).map((item) => box(item,false))
  ];
  const addedRegions = [];
  const coreByTopic = {};
  const attributeById = {};
  const lineCores = {};
  const nodeLabels = {};
  const keywords = [...(base.keywords ?? Object.entries(base.attrs).flatMap(([id,attr]) =>
    (attr.evidence ?? []).map((hit) => ({ ...hit,id,keyword:attr.label }))
  ))];
  const evidenceKeys = new Set(keywords.map(spanKey));
  const attrsByTopic = Map.groupBy(catalog.attributes, (attr) => attr.topic);
  let previousCore;

  for (const topic of catalog.topics) {
    const anchored = layout.topicAnchors?.[topic.id];
    const inherited = base.headingTopics?.[topic.heading];
    const canReuse = inherited && !anchored && !Object.values(coreByTopic).includes(inherited);
    const id = canReuse ? inherited : 'kioku-core-' + topic.id;
    if (!canReuse) {
      const anchor = anchored ? (cores[anchored.node] ?? attrs[anchored.node])
        : cores[inherited] ?? cores[previousCore] ?? Object.values(cores)[0];
      if (!anchor || cores[id]) throw new Error('Invalid graph anchor for ' + topic.id);
      const node = { label:topic.label,color:anchor.color,headingLine:topic.start };
      const goal = { x:anchor.x+(anchored?.dx ?? 160), y:anchor.y+(anchored?.dy ?? 150) };
      cores[id] = place(node,true,anchor,goal,occupied,bounds);
      addedRegions.push(occupied.at(-1));
    }
    coreByTopic[topic.id] = id;
    nodeLabels[id] = topic.label;
    previousCore = id;
    for (let n = topic.start; n <= topic.end; n++) lineCores[n] = id;
  }

  // Allocate neighboring space to each topic before giving it its next attribute.
  const groups = catalog.topics.map(({ id }) => [coreByTopic[id],attrsByTopic.get(id) ?? []]);
  const steps = Math.max(0,...groups.map(([,items]) => items.length));
  for (let index=0;index<steps;index++) {
    for (const [coreId,items] of groups) {
      const item = items[index];
      if (!item) continue;
      const alias = layout.attributeAliases?.[item.id];
      const id = alias ?? 'kioku-attr-' + item.id;
      if (alias) {
        if (!attrs[alias]) throw new Error('Unknown graph attribute alias: ' + alias);
        if (!attrs[alias].bridge.includes(coreId)) attrs[alias].bridge.push(coreId);
      } else {
        const parent = cores[coreId];
        const angle = index * 2.39996;
        const goal = { x:parent.x+132*Math.cos(angle),y:parent.y+132*Math.sin(angle) };
        const node = { label:layout.shortLabels?.[item.id] ?? compactLabel(item.label),
                       color:parent.color,bridge:[coreId],kiokuNode:true };
        if (attrs[id]) throw new Error('Duplicate graph attribute: ' + id);
        attrs[id] = place(node,false,parent,goal,occupied,bounds);
        addedRegions.push(occupied.at(-1));
      }
      attributeById[item.id] = id;
      nodeLabels[id] ??= item.label;
    }
  }

  for (const hit of catalog.evidence) {
    const id = attributeById[hit.attribute];
    if (!id) throw new Error('Missing graph attribute for ' + hit.attribute);
    const end = hit.start + hit.keyword.length;
    if (hit.text.slice(hit.start,end)!==hit.keyword) throw new Error('Invalid Kioku evidence on line '+hit.line);
    // SQLite's Kioku offsets follow JavaScript UTF-16; the reference graph stores code points.
    const offset = Array.from(hit.text.slice(0,hit.start)).length;
    const link = { id,line:hit.line,offset,keyword:hit.keyword };
    const key = spanKey(link);
    if (!evidenceKeys.has(key)) {
      keywords.push(link);
      evidenceKeys.add(key);
    }
  }

  return {
    ...base,cores,attrs,keywords,
    kioku:{ coreByTopic,attributeById,lineCores,nodeLabels },
    bounds:extendBounds(bounds,addedRegions)
  };
}
