function branchScopes(stage) {
  const outgoing = new Map(stage.nodes.map(node => [node.id, []]));
  const remaining = new Map(stage.nodes.map(node => [node.id, 0]));
  for (const edge of stage.edges) {
    if (edge.kind === 'return') continue;
    outgoing.get(edge.from).push(edge);
    remaining.set(edge.to, remaining.get(edge.to) + 1);
  }

  const forks = new Set();
  for (const edges of outgoing.values()) {
    const nextCount = edges.filter(edge => (edge.kind || 'next') === 'next').length;
    for (const edge of edges) {
      const kind = edge.kind || 'next';
      if (kind === 'branch' || kind === 'note' || (kind === 'next' && nextCount > 1)) {
        forks.add(edge);
      }
    }
  }

  const ready = stage.nodes.filter(node => remaining.get(node.id) === 0).map(node => node.id);
  const scopes = new Map(ready.map(id => [id, new Set()]));
  for (let i = 0; i < ready.length; i += 1) {
    const id = ready[i];
    const fromScopes = scopes.get(id);
    for (const edge of outgoing.get(id)) {
      const edgeScopes = new Set(fromScopes);
      if (forks.has(edge)) edgeScopes.add(edge);

      // At a join, retain only the branch scopes common to every incoming path.
      const previous = scopes.get(edge.to);
      if (previous) {
        for (const scope of previous) {
          if (!edgeScopes.has(scope)) previous.delete(scope);
        }
      } else {
        scopes.set(edge.to, edgeScopes);
      }

      const count = remaining.get(edge.to) - 1;
      remaining.set(edge.to, count);
      if (count === 0) ready.push(edge.to);
    }
  }

  return {outgoing, forks, scopes};
}

function isFirstLevelBranch(edge, forks, scopes) {
  // Return edges describe backtracking without opening or closing a forward scope.
  return (forks.has(edge) || edge.kind === 'return') && scopes.get(edge.from)?.size === 0;
}

function firstLevelBranches(stage) {
  const {forks, scopes} = branchScopes(stage);
  return stage.edges.filter(edge => isFirstLevelBranch(edge,forks,scopes));
}

function firstLevelPaths(stage, {forks, scopes}) {
  const paths = [];
  stage.edges.forEach((edge,index) => {
    if (!isFirstLevelBranch(edge,forks,scopes)) return;
    const edges = stage.edges.filter(item => item === edge || scopes.get(item.from)?.has(edge));
    // Include the genuine trigger, join and return target without unfolding another branch.
    const nodes = new Set(edges.flatMap(item => [item.from,item.to]));
    paths.push({edge,index,nodes,edges});
  });
  return paths;
}

function projectFlatStage(stage, expandedBranches, showAll, keepMainline, groupIds) {
  const analysis = branchScopes(stage);
  const paths = firstLevelPaths(stage,analysis);
  const branchEntries = paths.map(({edge,index,edges}) => ({edge,index,expandable:edges.length > 1}));
  if (showAll) return {nodes:stage.nodes,edges:stage.edges,branchEntries};

  const visibleNodes = new Set(paths.map(({edge}) => edge.to));
  for (const {id} of stage.nodes) {
    if ((keepMainline || groupIds?.has(id)) && analysis.scopes.get(id).size === 0) visibleNodes.add(id);
  }
  for (const path of paths) {
    if (!expandedBranches.has(path.index) || path.edges.length < 2) continue;
    for (const id of path.nodes) visibleNodes.add(id);
  }

  const nodes = stage.nodes.filter(node => visibleNodes.has(node.id));
  const edges = stage.edges.filter(edge => visibleNodes.has(edge.from) && visibleNodes.has(edge.to));
  return {nodes,edges,branchEntries};
}

function projectStage(stage, expandedBranches, showAll, keepMainline = false, isGroupOpen = () => showAll) {
  if (!stage.nodes.some(node => node.parent)) {
    return projectFlatStage(stage, expandedBranches, showAll, keepMainline);
  }

  const children = new Map();
  const roots = stage.nodes.filter(node => !node.parent);
  const rootIds = new Set(roots.map(node => node.id));
  for (const node of stage.nodes) {
    if (!node.parent) continue;
    if (!children.has(node.parent)) children.set(node.parent, []);
    children.get(node.parent).push(node);
  }

  // A parent describes a breakdown. Only authored edges express execution order.
  const rootGraph = {nodes:roots, edges:stage.edges.filter(edge => rootIds.has(edge.from) && rootIds.has(edge.to))};
  const projected = projectFlatStage(rootGraph, expandedBranches, showAll, keepMainline, children);
  const nodes = [];
  const depth = new Map();
  const stack = projected.nodes.map(node => ({node, level:0})).reverse();
  while (stack.length) {
    const {node, level} = stack.pop();
    nodes.push(node);
    depth.set(node.id, level);
    const direct = children.get(node.id);
    if (!direct || !isGroupOpen(node.id)) continue;
    for (let i = direct.length - 1; i >= 0; i--) stack.push({node:direct[i], level:level+1});
  }
  return {
    nodes, children, depth, branchEntries:projected.branchEntries,
    edges:stage.edges.filter(edge => depth.has(edge.from) && depth.has(edge.to))
  };
}

function compactStageMap(map) {
  const {nodes,edges} = projectStageMap(map,new Set(),false);
  return {nodes,edges};
}

function projectStageMap(map, expandedBranches, showAll) {
  const analysis = branchScopes(map);
  const {outgoing,forks,scopes} = analysis;
  const depth = id => scopes.get(id).size;
  const isCompactEdge = edge => depth(edge.from) <= 1 && depth(edge.to) <= 1 &&
    (!(forks.has(edge) || edge.kind === 'return') || depth(edge.from) === 0);
  const openedEdges = new Set();
  const visibleNodes = new Set(map.nodes.filter(node => depth(node.id) <= 1).map(node => node.id));
  const branchEntries = firstLevelPaths(map,analysis).map(({edge,index,edges,nodes}) => {
    const expandable = edges.some(item => !isCompactEdge(item));
    if (!showAll && expandable && expandedBranches.has(index)) {
      for (const item of edges) openedEdges.add(item);
      for (const id of nodes) visibleNodes.add(id);
    }
    return {edge,index,expandable};
  });
  if (showAll) return {nodes:map.nodes,edges:map.edges,branchEntries};

  const hidden = new Set();
  const bridges = [];
  const edges = map.edges.filter(edge => {
    if (isCompactEdge(edge) || openedEdges.has(edge)) return true;
    if (!visibleNodes.has(edge.from)) return false;
    hidden.add(edge.from);
    if (edge.kind !== 'return') bridges.push(edge);
    return false;
  });

  // Connect visible stages across hidden paths while labeling that part of the route.
  const destinations = new Map();
  for (const edge of edges) {
    if (edge.kind === 'return') continue;
    if (!destinations.has(edge.from)) destinations.set(edge.from,new Set());
    destinations.get(edge.from).add(edge.to);
  }
  for (const bridge of bridges) {
    const pending = [bridge.to];
    const visited = new Set();
    if (!destinations.has(bridge.from)) destinations.set(bridge.from,new Set());
    const targets = destinations.get(bridge.from);
    while (pending.length) {
      const id = pending.pop();
      if (visited.has(id)) continue;
      visited.add(id);
      if (visibleNodes.has(id)) {
        if (targets.has(id)) continue;
        targets.add(id);
        edges.push({from:bridge.from,to:id,kind:'collapsed',label:'含折叠的子分支'});
      } else {
        for (const edge of outgoing.get(id)) pending.push(edge.to);
      }
    }
  }
  const nodes = map.nodes.filter(node => visibleNodes.has(node.id))
    .map(node => ({...node,hasHiddenStages:hidden.has(node.id)}));
  return {nodes,edges,branchEntries};
}
