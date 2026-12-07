/*
 * The full reference graph is rendered by its original generator. This view adds
 * the December revision, keeping the original graph's navigation and edge numbers.
 */
const sourceRepository = "https://github.com/zdx3578/TddESCat/blob/";
const designSnapshot = "0fdf5d52805801c8c5943ca9721cee393d7b4df5";
const implementationSnapshot = "8335d6aecba9b166308975d2b71f5a468a57a8e5";
// Stable counts from the c9f5aed panorama. The merged graph appends new entries.
const previousNodeCount = 310;
const previousEdgeCount = 1343;

const overviewSections = [
  {title:"从零生长与复用", steps:["SeedFromPublicEffect","ReopenResidual","RecursiveConceptReuse"]},
  {title:"认知损失与区别实验", steps:["InputAbstractionComparison","CognitivePressureAndSensitivity","DesignDiscriminatingExperiment"]},
  {title:"动作、结算与再次探测", steps:["SettleEachPurpose","CausalCoverageFrontier","ScopeAwareActionPurposes"]},
  {title:"查询、代数与普通读者", steps:["ObservationQuery","TypedQueryResultContract","RelationalSetOperations"]},
  {title:"计算监控与物理选择", steps:["MeasureComputationalPressure","CompileFromSemanticReads","CertifyPhysicalChoice"]},
  {title:"独立验证与递归回流", steps:["CertifyPhysicalChoice","VerifyIndependentClaims","RecursiveEvolution"]},
];

const viewerStyle = `
#revision-navigation,#revision-workspace{font-family:"PingFang SC","Microsoft YaHei",system-ui,sans-serif;color:#102d37}
#revision-navigation{display:flex;flex-wrap:wrap;align-items:center;gap:7px;padding:8px clamp(12px,3vw,42px);background:#f5f9f8;border-bottom:1px solid #b4c6c6}
#revision-navigation button{padding:8px 14px;font-size:14px;line-height:1.3;border-radius:6px}
#revision-navigation button[aria-pressed="true"]{background:#164e50;color:white;border-color:#164e50}
body[data-revision-view="update"]>header,body[data-revision-view="update"]>.workspace{display:none}
#revision-workspace{padding:18px clamp(12px,3vw,42px) 35px;max-width:1730px;margin:auto;line-height:1.56}
#revision-workspace[hidden],#revision-navigation[hidden]{display:none}
#revision-workspace *{box-sizing:border-box;min-width:0}
#revision-workspace h1{font-size:clamp(21px,2.5vw,32px);line-height:1.25;color:#143f46}
#revision-workspace h2{margin:16px 0 6px;font-size:19px;color:#143f46}
#revision-workspace h3{margin:12px 0 5px;font-size:15px;color:#244e57}
#revision-workspace h4{margin:8px 0 2px;font-size:13px;color:#365d60}
#revision-workspace p,#revision-workspace ul{margin:4px 0 10px}
#revision-workspace ul{padding-left:21px}
#revision-workspace a{color:#0d585f;text-underline-offset:.17em;overflow-wrap:anywhere}
#revision-workspace p,#revision-workspace li,#revision-workspace label,#revision-workspace a{overflow-wrap:anywhere}
#revision-workspace button:focus-visible,#revision-workspace a:focus-visible,#revision-workspace summary:focus-visible,#revision-workspace input:focus-visible,#revision-workspace select:focus-visible,#revision-navigation button:focus-visible{outline:3px solid #be7026;outline-offset:2px}
.revision-overview{margin:13px 0 9px;border-top:1px solid #bdcecd;border-bottom:1px solid #bdcecd;padding:8px 0 10px}
#revision-workspace .revision-overview>summary{font-size:16px;font-weight:700;color:#143f46}
.revision-overview-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:7px 15px}
.revision-overview-row{padding:5px 0;line-height:1.5}
.revision-overview-row strong{display:block;font-size:13px}
.revision-overview-row a,.revision-overview-row span{font-size:13px}
@media(max-width:980px){.revision-overview-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:740px){.revision-overview-grid{grid-template-columns:1fr}}
.revision-meta{font-size:13px;color:#425d65}
.revision-columns{display:grid;grid-template-columns:minmax(215px,1fr) minmax(0,3fr);gap:18px;align-items:start;margin-top:14px}
.revision-index,.revision-content{background:#fff;border:1px solid #c8d8d8;border-radius:10px;padding:clamp(12px,2vw,22px)}
#revision-workspace .revision-index h2,#revision-workspace .revision-content>h2:first-child{margin-top:0}
.revision-index>label,.revision-filters>label{display:block;margin:9px 0;font-size:13px;font-weight:650}
.revision-index input,.revision-index select,.revision-filters select{display:block;width:100%;max-width:none;margin-top:3px;min-height:36px;border:1px solid #8fa9ac;border-radius:5px;padding:5px 7px;background:#fff}
.revision-index summary{margin:8px 0;color:#1f474e}
.revision-index ul{list-style:none;padding-left:8px!important;border-left:2px solid #c5dcda}
.revision-index li{margin:.2rem 0}
#revision-workspace .revision-index li>a{display:block;padding:5px 7px;text-decoration:none;border-radius:3px}
#revision-workspace a[aria-current="true"]{font-weight:700;background:#deefeb;color:#123d42}
.revision-steps{display:flex;align-items:baseline;flex-wrap:wrap;gap:5px}
.revision-steps a,.revision-peer{display:inline-block;padding:4px 8px;border:1px solid #b8d2d1;border-radius:4px;background:#f5fbfa}
.revision-route{border-bottom:1px solid #c8d8d8;margin-bottom:13px;padding-bottom:9px}
.revision-port-map{display:grid;grid-template-columns:minmax(0,1fr) auto minmax(0,1fr) auto minmax(0,1fr);align-items:center;gap:5px;margin:9px 0 15px}
.revision-map-box{height:100%;padding:10px;border:1px solid #b8d2d1;border-radius:6px;background:#f4faf9}
.revision-map-box strong,.revision-map-box span{display:block}
.revision-map-box a{display:block;margin:3px 0}
.revision-map-peer{padding:4px 0;border-top:1px solid #c6d9d8}
.revision-map-peer span{font-size:13px;color:#244b50;line-height:1.45}
.revision-map-box details{margin-top:6px}
.revision-map-box.revision-center{height:auto;background:#165457;color:white;text-align:center;padding:13px 9px}
.revision-arrow{font-size:17px;color:#35686b}
.revision-pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.revision-filters{display:flex;gap:10px;flex-wrap:wrap}
.revision-edges{border-left:3px solid #9dbfbd;padding-left:10px;margin:10px 0}
.revision-edges summary{font-size:14px;color:#163f45}
.revision-edges p{font-size:13px}
.revision-status{display:inline-block;font-size:12px;font-weight:600;line-height:1.45;padding:1px 7px;color:#554021;background:#f7ecd8;border-radius:4px}
.revision-status[data-status="已接入"]{color:#174d43;background:#dcefe6}
.revision-status[data-status="局部接入"]{color:#594514;background:#f9edc7}
@media(max-width:900px){.revision-columns{grid-template-columns:minmax(182px,.8fr) minmax(0,2fr);gap:10px}.revision-index,.revision-content{padding:12px}}
@media(max-width:740px){.revision-columns,.revision-pair{grid-template-columns:1fr}.revision-index #revision-groups{max-height:230px;overflow:auto}.revision-columns{gap:10px}.revision-port-map{grid-template-columns:1fr}.revision-map-box{height:auto}.revision-arrow{text-align:center;line-height:.9;transform:rotate(90deg)}.revision-map-box a{display:inline-block;margin:3px 7px 3px 0}}
@media print{#revision-navigation,.revision-index,.revision-filters{display:none!important}.revision-columns{display:block}#revision-workspace{padding:0}}
`;

const viewerMarkup = `
<nav id="revision-navigation" hidden aria-label="脑图视图">
  <button type="button" id="revision-show-update" aria-pressed="true">本轮框架与接口</button>
  <button type="button" id="revision-show-full" aria-pressed="false">全景图与逐边审阅</button>
</nav>
<section id="revision-workspace" hidden aria-label="修订后的模块与连接">
  <h1>自主生长世界模型 · 框架与接口</h1>
  <p id="revision-counts" class="revision-meta"></p>
  <details class="revision-overview" id="revision-overview"><summary>两天框架全貌</summary>
    <div class="revision-overview-grid" id="revision-overview-grid"></div>
  </details>
  <div class="revision-columns">
    <section class="revision-index" aria-label="模块与专题导航">
      <h2>按职责查找</h2>
      <label>搜索模块、对象或接口<input type="search" id="revision-search" autocomplete="off"></label>
      <label>实现状态<select id="revision-status"><option value="">全部状态</option></select></label>
      <div id="revision-groups"></div>
    </section>
    <section class="revision-content" aria-label="专题与节点">
      <div class="revision-route">
        <label for="revision-route"><strong>闭环路线</strong></label>
        <select id="revision-route" style="max-width:100%"><option value="">直接查看节点</option></select>
        <div id="revision-route-body"></div>
      </div>
      <article id="revision-detail" aria-live="polite"></article>
    </section>
  </div>
</section>`;

// Kept self-contained because this function is embedded in a single offline HTML file.
function installRevisionViewer(config) {
  const byId = id => document.getElementById(id);
  const graph = JSON.parse(byId("graphData").textContent);
  const additions = config.additions;
  const reference = new Map(graph.nodes.map(node => [node.id, node]));
  const modules = new Map(additions.nodes.map(node => [node.id, node]));
  const connected = new Set(additions.edges.flatMap(edge => [edge.from, edge.to]));
  const names = id => modules.get(id)?.title ?? reference.get(id)?.cn ?? id;
  const escape = value => String(value ?? "").replace(/[&<>"']/g, character =>
    ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[character]);
  const statusMark = status => '<span class="revision-status" data-status="' + escape(status) + '">' + escape(status) + '</span>';
  const list = items => '<ul>' + items.map(item => '<li>' + escape(item) + '</li>').join("") + '</ul>';
  const hashFor = id => "#revision-node/" + encodeURIComponent(id);
  const nodeLink = id => '<a href="' + escape(hashFor(id)) + '"' +
    (id === activeNode ? ' aria-current="true"' : '') + '>' + escape(names(id)) + '</a>';
  const oldGraphNode = id => '<button type="button" data-revision-locate="' + escape(id) + '">在全景图定位此节点</button>';
  const routeSelect = byId("revision-route");
  const statusSelect = byId("revision-status");
  const search = byId("revision-search");
  let activeNode = additions.nodes[0].id;
  let activeRoute = additions.routes.findIndex(route => route.steps[0] === activeNode);
  let currentView = "update";

  function sourceItem(entry) {
    const text = typeof entry === "string" ? entry : entry.label;
    let target = typeof entry === "string" ? entry : entry.url;
    const match = target?.match(/^((?:docs|julia|src|test|tests|config)\/[^#]+)(#L\d+(?:-L\d+)?)?$/);
    if (match) {
      const snapshot = match[1].startsWith("docs/") ? config.designSnapshot : config.implementationSnapshot;
      target = config.sourceRepository + snapshot + "/" + match[1].split("/").map(encodeURIComponent).join("/") + (match[2] || "");
    }
    if (!/^https:\/\/github\.com\//i.test(target)) return '<li>' + escape(text) + '</li>';
    return '<li><a target="_blank" rel="noopener noreferrer" href="' + escape(target) + '">' + escape(text) + '</a></li>';
  }

  function renderOverview() {
    const rows = config.overviewSections.map(group => {
      const segments = group.steps.map((id, index) => {
        if (index === 0) return nodeLink(id);
        const previous = group.steps[index - 1];
        const edge = additions.edges.find(item => item.from === previous && item.to === id);
        return '<span title="' + escape(edge.payload) + '"> → </span>' + nodeLink(id);
      });
      return '<div class="revision-overview-row"><strong>' + escape(group.title) + '</strong>' + segments.join("") + '</div>';
    });
    byId("revision-overview-grid").innerHTML = rows.join("");
  }

  function renderDirectory() {
    const query = search.value.trim().toLocaleLowerCase();
    const status = statusSelect.value;
    const grouped = new Map();
    for (const node of additions.nodes) {
      const terms = [node.id, node.title, names(node.owner), node.algorithm, ...node.inputs, ...node.outputs].join(" ").toLocaleLowerCase();
      if ((status && node.status !== status) || (query && !terms.includes(query))) continue;
      if (!grouped.has(node.owner)) grouped.set(node.owner, []);
      grouped.get(node.owner).push(node);
    }
    const entries = [...grouped.entries()].map(([owner, nodes]) => {
      const children = nodes.map(node => '<li>' + nodeLink(node.id) + '</li>').join("");
      return '<details open><summary>' + escape(names(owner)) + '（' + nodes.length + '）</summary><ul>' + children + '</ul></details>';
    });
    if (query && !status) {
      const oldMatches = [...connected].filter(id => !modules.has(id) && (names(id) + " " + id).toLocaleLowerCase().includes(query));
      if (oldMatches.length) entries.push('<details open><summary>旧图中的连接端点（' + oldMatches.length + '）</summary><ul>' +
        oldMatches.map(id => '<li>' + nodeLink(id) + '</li>').join("") + '</ul></details>');
    }
    byId("revision-groups").innerHTML = entries.join("") || '<p>当前筛选下没有匹配结果。</p>';
  }

  function renderRoute() {
    routeSelect.value = activeRoute < 0 ? "" : String(activeRoute);
    const route = additions.routes[activeRoute];
    byId("revision-route-body").innerHTML = route ?
      '<p class="revision-steps">' + route.steps.map(nodeLink).join('<span aria-hidden="true">→</span>') +
      '</p><p><strong>闭环判据</strong>　' + escape(route.check) + '</p>' : "";
  }

  function edgeDetails(edge) {
    const serial = Number.isInteger(edge.number) ? '关系 ' + edge.number + ' · ' : '';
    const source = edge.reference ? '<ul>' + sourceItem(edge.reference) + '</ul>' : '';
    return '<details class="revision-edges"><summary>' + serial + escape(names(edge.from)) + ' → ' +
      escape(names(edge.to)) + '　' + statusMark(edge.status) + '</summary><p>' +
      nodeLink(edge.from) + ' → ' + nodeLink(edge.to) + '</p><p><strong>传递内容</strong>　' + escape(edge.payload) +
      '</p><p><strong>连接依据</strong>　' + escape(edge.why) + '</p>' + source + '</details>';
  }

  function portGroup(label, relations, endpoint) {
    const payloadsByPeer = new Map();
    for (const edge of relations) {
      const peer = edge[endpoint];
      if (!payloadsByPeer.has(peer)) payloadsByPeer.set(peer, []);
      payloadsByPeer.get(peer).push(edge.payload);
    }
    const peers = [...payloadsByPeer].map(([id, payloads]) => '<div class="revision-map-peer">' + nodeLink(id) +
      payloads.map(payload => '<span>' + escape(payload) + '</span>').join("") + '</div>');
    const remaining = peers.length > 3 ? '<details><summary>查看其余 ' + (peers.length - 3) +
      ' 个端点</summary>' + peers.slice(3).join("") + '</details>' : '';
    return '<div class="revision-map-box"><strong>' + label + '（' + peers.length + '）</strong>' +
      (peers.length ? peers.slice(0, 3).join("") + remaining : '<span>本轮未登记此方向连接</span>') + '</div>';
  }

  function renderDetail() {
    const node = modules.get(activeNode);
    const oldNode = reference.get(activeNode);
    const incoming = additions.edges.filter(edge => edge.to === activeNode);
    const outgoing = additions.edges.filter(edge => edge.from === activeNode);
    const parentId = node ? node.owner : oldNode?.parent;
    const html = ['<h2>' + escape(names(activeNode)) + '</h2>'];
    if (parentId) html.push('<p class="revision-meta">所属职责或阅读上级　' + nodeLink(parentId) + '</p>');
    if (node) {
      html.push('<p>' + statusMark(node.status) + '</p>');
    } else {
      html.push('<p>' + escape(oldNode?.detail) + '</p>');
    }
    if (oldNode) html.push(oldGraphNode(activeNode));
    const children = additions.nodes.filter(item => item.owner === activeNode);
    if (children.length) html.push('<h3>本轮所属功能</h3><p class="revision-steps">' + children.map(item => nodeLink(item.id)).join(' ') + '</p>');
    html.push('<h3>本轮直接连接</h3><div class="revision-port-map">' +
      portGroup("上游端点", incoming, "from") + '<span class="revision-arrow" aria-hidden="true">→</span>' +
      '<div class="revision-map-box revision-center"><strong>' + escape(names(activeNode)) + '</strong></div>' +
      '<span class="revision-arrow" aria-hidden="true">→</span>' + portGroup("下游端点", outgoing, "to") + '</div>');
    if (node) {
      html.push('<div class="revision-pair"><div><h3>输入与读取对象</h3>' + list(node.inputs) +
        '</div><div><h3>输出与交付对象</h3>' + list(node.outputs) + '</div></div>' +
        '<h3>计算与判断</h3><p>' + escape(node.algorithm) + '</p><h3>验证条件</h3><p>' + escape(node.check) + '</p>');
      if (node.code.length) html.push('<h3>源码与设计定位</h3><ul>' + node.code.map(sourceItem).join("") + '</ul>');
    }
    if (incoming.length || outgoing.length) {
      html.push('<h3>逐条查看载荷与依据</h3>' + [...incoming, ...outgoing].map(edgeDetails).join(""));
    }
    byId("revision-detail").innerHTML = html.join("");
  }

  function render() {
    renderOverview();
    renderDirectory();
    renderRoute();
    renderDetail();
  }

  function setView(view) {
    currentView = view;
    document.body.dataset.revisionView = view;
    byId("revision-workspace").hidden = view !== "update";
    byId("revision-show-update").setAttribute("aria-pressed", String(view === "update"));
    byId("revision-show-full").setAttribute("aria-pressed", String(view === "full"));
  }

  function followFragment() {
    const match = /^#revision-node\/([^/]+)$/.exec(location.hash);
    if (!match) return;
    let id;
    try { id = decodeURIComponent(match[1]); } catch { return; }
    if (!reference.has(id) && !modules.has(id)) return;
    activeNode = id;
    if (activeRoute >= 0 && !additions.routes[activeRoute].steps.includes(id)) activeRoute = -1;
    setView("update");
    render();
  }

  function locateOnFullMap(id) {
    setView("full");
    const lookup = byId("search");
    lookup.value = id;
    lookup.dispatchEvent(new Event("input", {bubbles:true}));
    const target = [...byId("matches").querySelectorAll("[data-select]")].find(item => item.dataset.select === id);
    if (target) target.click();
    byId("detail").scrollIntoView({block:"nearest"});
  }

  const referenceNodeIds = new Set(config.referenceNodeIds);
  const updateOnly = additions.nodes.filter(node => !referenceNodeIds.has(node.id)).length;
  byId("revision-counts").textContent = "基线 " + config.oldNodeCount + " 个节点、" + config.oldEdgeCount +
    " 条显式关系。本轮展开 " + additions.nodes.length + " 个功能节点（新增标识 " + updateOnly +
    " 个）、" + additions.edges.length + " 条具名连接、" + additions.routes.length + " 条闭环阅读路线。";
  for (const status of new Set(additions.nodes.map(node => node.status))) statusSelect.add(new Option(status, status));
  additions.routes.forEach((route, index) => routeSelect.add(new Option(route.title, String(index))));
  search.addEventListener("input", renderDirectory);
  statusSelect.addEventListener("change", renderDirectory);
  routeSelect.addEventListener("change", () => {
    activeRoute = routeSelect.value === "" ? -1 : Number(routeSelect.value);
    const route = additions.routes[activeRoute];
    if (route) {
      activeNode = route.steps[0];
      if (location.hash !== hashFor(activeNode)) location.hash = hashFor(activeNode);
    }
    render();
  });
  byId("revision-workspace").addEventListener("click", event => {
    const hit = event.target.closest("[data-revision-locate]");
    if (hit) {
      locateOnFullMap(hit.dataset.revisionLocate);
      return;
    }
    const link = event.target.closest('a[href^="#revision-node/"]');
    if (link && event.button === 0 && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
      event.preventDefault();
      const targetHash = link.getAttribute("href");
      if (location.hash === targetHash) followFragment();
      else location.hash = targetHash;
    }
  });
  byId("revision-show-update").addEventListener("click", () => {
    if (currentView === "full") {
      const selected = byId("detail").querySelector(".identifier")?.textContent;
      if (selected && (connected.has(selected) || modules.has(selected) || additions.nodes.some(item => item.owner === selected))) {
        if (activeNode !== selected) activeRoute = -1;
        activeNode = selected;
        if (location.hash !== hashFor(activeNode)) location.hash = hashFor(activeNode);
      }
    }
    setView("update");
    render();
  });
  byId("revision-show-full").addEventListener("click", () => setView("full"));
  window.addEventListener("hashchange", followFragment);
  byId("revision-overview").open = !window.matchMedia("(max-width: 740px)").matches;
  byId("revision-navigation").hidden = false;
  setView("update");
  render();
  followFragment();
}

export function enhanceHtml(originalHtml, additions, baseGraph) {
  if (!originalHtml.includes('id="graphData"') || !originalHtml.includes('id="matches"') ||
      !originalHtml.includes("</head>") || !originalHtml.includes("<body>") || !originalHtml.includes("</body>")) {
    throw new Error("源交互图缺少全景图数据或浏览器入口");
  }
  if (originalHtml.includes('id="revision-workspace"')) throw new Error("源交互图已经添加本轮视图");
  if (!additions.nodes.length) throw new Error("本轮视图缺少节点");
  if (baseGraph.nodes[previousNodeCount - 1]?.id !== "RationalTensorContraction" ||
      baseGraph.edges.length < previousEdgeCount) throw new Error("全景图缺少原始基线或登记顺序发生变化");
  for (const section of overviewSections) {
    for (let index = 1; index < section.steps.length; index++) {
      const from = section.steps[index - 1], to = section.steps[index];
      if (!additions.edges.some(edge => edge.from === from && edge.to === to)) {
        throw new Error("总览缺少已登记的有向边 " + from + " → " + to);
      }
    }
  }
  const config = {
    additions, sourceRepository, designSnapshot, implementationSnapshot, overviewSections,
    oldNodeCount: previousNodeCount,
    oldEdgeCount: previousEdgeCount,
    referenceNodeIds: baseGraph.nodes.slice(0, previousNodeCount).map(node => node.id),
  };
  const script = '<script type="application/json" id="revision-data">' +
    JSON.stringify(config).replace(/</g, "\\u003c") + '</script><script>(' +
    installRevisionViewer.toString() + ')(JSON.parse(document.getElementById("revision-data").textContent));</script>';
  return originalHtml.replace("</head>", () => '<style>' + viewerStyle + '</style></head>')
    .replace("<body>", () => '<body>' + viewerMarkup)
    .replace("</body>", () => script + '</body>');
}
