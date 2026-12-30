"use strict";
const byId = id => document.getElementById(id);
const cases = JSON.parse(byId("cases").textContent);
const $ = (tag, value, cls) => {
  const element = document.createElement(tag);
  if (cls) element.className = cls;
  if (value != null) element.textContent = value;
  return element;
};
function control(label, action, active) {
  const button = $("button", label);
  button.onclick = action;
  if (active != null) button.setAttribute("aria-pressed", String(active));
  return button;
}
function svg(tag, attrs, label) {
  const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, value);
  if (label != null) element.textContent = label;
  return element;
}
const diff = value => value === null ? "无该引脚" : value === "" ? "未分配" : value;
const endpoint = (ref, pin) => !pin ? ref : /[."\[\]\\]/.test(ref + pin)
  ? JSON.stringify([ref, pin]) : ref + "." + pin;
const keyOf = i => endpoint(i.ref, i.pin) || "NET";
const labelOf = i => i.kind === "part_removed" ? "已移除" : i.kind === "part_added" ? "已新增" : "";
function valueOf(i, side) {
  if (labelOf(i) && !i[side + "_ref"]) return "无此器件";
  if (i[side] === "" && !i.pin) return "未填写";
  return diff(i[side]);
}
const advice = {
  swap:"请对照新版器件的数据手册，确认两脚的功能顺序以及与主控的对应关系。",
  detach:"引脚的网络字段已清空。请检查是否有意悬空，并在 EDA 内复查网络与布线。",
  attach:"原来未分配的引脚现在有网络。请确认器件允许此连接。",
  reroute:"核对原网络和目标网络的端点，确认信号归属与电压域符合改版要求。",
  device:"请核对替代料的引脚定义、额定参数和物料清单。",
  footprint:"请对照封装图检查引脚编号、焊盘尺寸及装配方向。",
  value:"请复核参数与单位，并确认采购清单同步更新。",
  identity:"同一位号对应不同的持久 ID。请核对是否更换器件或重新导出，再解释引脚差异。",
  net_candidate:"缺少足够的共同端点来确认纯改名。请核实完整网表和外部端口。",
  net_rename:"板内成员完全相同。请核查依赖网络名称的外部端口、测试或设计规则。",
  ref_rename:"持久 ID 一致。请同步更新装配图、测试点说明和物料清单。",
  pin_added:"请核对新增的脚号、网络与器件封装。",
  pin_removed:"新版不再声明该脚号。请核对是否改了编号或漏导出了焊盘。",
  part_removed:"请确认删件意图，并核对原先依赖该器件的网络。",
  part_added:"请核对新增器件的引脚归属、物料清单及封装。"
};
let current, report, selected, side, filter, focusRef, visible, shown;
const selectCase = index => {
  current = cases[index];
  report = current.result;
  byId("title").textContent = current.title;
  const a = report.before, b = report.after;
  const count = k => a[k] === b[k] ? b[k] : a[k] + " → " + b[k];
  byId("context").textContent = count("parts") + " 个器件 · " + count("pins") + " 个引脚 · " +
    count("networks") + " 个网络 · ID 匹配 " + report.matched_by_id + " / " + report.matched +
    " · 同网引脚对减少 " + report.lost + "，新增 " + report.gained;
  byId("verdict").textContent = {review:"待核对 " + (report.changed_pins + report.review) + " 项",
    renamed:"仅改名 · 同网关系未变", unchanged:"未发现差异"}[report.verdict];
  byId("verdict").className = report.verdict === "review" ? "warn" : "";
  const plan = report.intent, block = byId("intent");
  block.hidden = !plan;
  if (plan) {
    block.className = plan.ok ? "" : "fail";
    block.open = !plan.ok;
    block.replaceChildren($("summary", (plan.ok ? "符合清单" : "清单不符") +
      "　已匹配 " + plan.matched + "/" + plan.expected + "　计划外 " + plan.unexpected.length +
      "　未执行 " + plan.missing.length + (plan.bound ? "　已绑定版本" : "　未绑定版本")));
    for (const [title, items] of [["计划外",plan.unexpected],["未执行",plan.missing]]) {
      for (const item of items) {
        const issue = report.issues.find(i => i.kind === item.kind && i.ref === item.ref &&
          i.pin === item.pin && i.before === item.before && i.after === item.after);
        const text = title + "　" + keyOf(item) + "  " + valueOf(item,"before") + " → " + valueOf(item,"after");
        block.append(issue ? control(text, () => jump(issue)) : $("p", text));
      }
    }
    for (const [key,m] of Object.entries(plan.mismatches)) {
      block.append($("p", key + " 不符，预期 " + m.expected + "，实际 " + m.actual));
    }
  }
  const tracked = report.watch, watchBlock = byId("watch");
  watchBlock.hidden = !tracked;
  if (tracked) {
    watchBlock.replaceChildren($("summary", "接口追踪　" + tracked.before_ref + " → " +
      (tracked.after_ref || "已移除") + "　" + tracked.rows.length + " 个引脚有同网变化" +
      (tracked.identity_changed ? "　身份待核" : "")));
    for (const row of tracked.rows) {
      const before = row.before || "（空网或无此脚）";
      const after = row.after || "（空网或无此脚）";
      const line = $("p", tracked.before_ref + "." + row.pin + "　" + before + " → " + after +
        "　减少 " + row.lost + "，新增 " + row.gained);
      if (row.removed.length) line.append($("br"), $("span", "移除同网　" + row.removed.join("、")));
      if (row.added.length) line.append($("br"), $("span", "新增同网　" + row.added.join("、")));
      watchBlock.append(line);
    }
  }
  const impact = report.impact, impactBlock = byId("impact");
  impactBlock.hidden = !impact;
  if (impact) {
    const labels = {added:"新增网络", removed:"移除网络", rename:"网络改名",
      reroute:"网络改接", split:"网络拆分", merge:"网络合并",
      repartition:"网络重分配", modified:"网络成员变化"};
    impactBlock.replaceChildren($("summary", "全板网络影响　" + impact.changed +
      " 个网络区域　移除端点 " + impact.removed_endpoints + "，新增端点 " + impact.added_endpoints));
    for (const row of impact.rows) {
      const before = row.before_nets.join("、") || "（无）";
      const after = row.after_nets.join("、") || "（无）";
      const flags = row.flags.length ? "　" + row.flags.join("、") : "";
      const line = $("p", (labels[row.kind] || row.kind) + "　" + before + " → " + after +
        "　保留 " + row.retained + "，移除 " + row.removed + "，新增 " + row.added + flags);
      if (row.before_preview.length) line.append($("br"), $("span", "旧端点　" + row.before_preview.join("、")));
      if (row.after_preview.length) line.append($("br"), $("span", "新端点　" + row.after_preview.join("、")));
      impactBlock.append(line);
    }
  }
  const bom = report.bom, bomBlock = byId("bom");
  bomBlock.hidden = !bom;
  if (bom) {
    bomBlock.replaceChildren($("summary", "BOM 影响　" + bom.changes.length + " 件替换　" +
      bom.added.length + " 件新增　" + bom.removed.length + " 件移除　" +
      bom.group_deltas.length + " 个物料组数量变化"));
    const itemText = item => [item.device, item.value, item.footprint].filter(Boolean).join(" / ") || "（未填写）";
    for (const row of bom.changes) {
      const line = $("p", "替换　" + row.before_ref + " → " + row.after_ref + "　" +
        itemText(row.before) + " → " + itemText(row.after));
      bomBlock.append(line);
    }
    for (const row of bom.added) bomBlock.append($("p", "新增　" + row.ref + "　" + itemText(row.key)));
    for (const row of bom.removed) bomBlock.append($("p", "移除　" + row.ref + "　" + itemText(row.key)));
    for (const row of bom.group_deltas) {
      const delta = row.delta > 0 ? "+" + row.delta : String(row.delta);
      bomBlock.append($("p", "数量　" + itemText(row.key) + "　" +
        row.before_count + " → " + row.after_count + "（" + delta + "）"));
    }
  }
  reset();
};
function reset(group="all", keep=false) {
  filter = group;
  if (!keep) byId("query").value = "";
  const query = byId("query").value.toLowerCase().trim();
  visible = report.issues.filter(i => (filter === "all" || i.severity === filter) &&
    [keyOf(i),i.before_ref,i.after_ref,i.label,i.before,i.after].some(v => String(v ?? "").toLowerCase().includes(query)));
  shown = 100;
  byId("rows").scrollTop = 0;
  byId("rows").scrollLeft = 0;
  choose(visible[0]);
}
function jump(i) {
  if (!visible.includes(i)) reset();
  shown = Math.max(shown, visible.indexOf(i)+1);
  choose(i);
  byId("rows").querySelector('[aria-pressed=true]')?.scrollIntoView({block:"nearest",inline:"nearest"});
}
function choose(i) {
  selected = i;
  focusRef = null;
  side = i?.kind === "part_removed" || i?.kind === "pin_removed" ? "before" : "after";
  drawRows();
  drawBoard();
  drawDetail();
}
function drawRows() {
  const groups = [["all","全部",report.issues.length],["change","引脚",report.changed_pins],
    ["review","待核",report.review],["info","改名",report.info]];
  byId("filters").replaceChildren(...groups.map(([id,label,n]) =>
    control(label + " " + n, () => reset(id,true), id === filter)));
  byId("count").textContent = visible.length + " / " + report.issues.length + " 项";
  const list = byId("rows"), frag = document.createDocumentFragment();
  for (const i of visible.slice(0,shown)) {
    const button = control("", () => choose(i), i === selected);
    button.className = "row";
    const head = $("div",null,"flex spread");
    head.append($("b",keyOf(i)), $("span",i.label,"badge " + i.severity));
    button.append(head, $("p",valueOf(i,"before") + " → " + valueOf(i,"after")));
    frag.append(button);
  }
  if (!visible.length) frag.append($("p",report.issues.length ? "没有匹配的变更" : "这两版未检出差异","empty"));
  if (visible.length > shown) frag.append(control("再显示 100 项", () => {shown += 100; drawRows();}));
  list.replaceChildren(frag);
}
function inspect(ref) {
  const issues = report.issues.filter(i => i[side+"_ref"] === ref);
  if (issues.length && !issues.includes(selected)) {
    const prior = side;
    jump(issues[0]);
    side = prior;
  }
  focusRef = ref;
  drawBoard();
  byId("inventory").open = true;
}
function drawBoard() {
  const i = selected, parts = current[side].parts;
  const key = side + "_ref", ref = i?.[key], part = parts.find(p => p.ref === ref);
  const net = i && (i.pin || i.anchors) ? i[side] : null;
  const peers = new Set(net ? parts.filter(p => p.ref !== ref && Object.values(p.pins).includes(net)).map(p=>p.ref) : []);
  const changes = new Set(report.issues.map(x => x[key]).filter(Boolean));
  const located = parts.filter(p => p.x != null && p.y != null);
  const map = byId("map");
  map.replaceChildren();
  for (const s of ["before","after"]) byId(s).setAttribute("aria-pressed",String(side === s));
  byId("mapTitle").textContent = located.length ? "器件位置" : "器件列表";
  byId("coord").textContent = part?.x != null && part?.y != null
    ? part.ref + "  (" + part.x + ", " + part.y + ") mil" : current[side].name;
  const inspected = parts.find(p => p.ref === (focusRef || ref));
  const inventory = byId("inventory");
  inventory.hidden = !inspected;
  inventory.open = !!focusRef;
  if (inspected) {
    inventory.querySelector("summary").textContent = [inspected.ref,inspected.device,inspected.value,
      inspected.footprint,(side === "after" ? "改版后" : "改版前") + "全部引脚"].filter(Boolean).join(" · ");
    inventory.querySelector("p").textContent = Object.entries(inspected.pins)
      .map(([pin,n])=>endpoint(inspected.ref,pin) + "  " + diff(n)).join("　|　");
  }
  const fallback = () => {
    map.append($("p",located.length ? "器件过多，切换到位号列表" : "网表无位置坐标，按位号查看","empty"));
    const box = $("div",null,"fallback");
    const sorted = [...parts].sort((p,q)=>rank(q)-rank(p));
    for (const p of sorted.slice(0,500)) {
      const b = control(p.ref + (peers.has(p.ref) ? " · 同网" : changes.has(p.ref) ? " · 变更" : ""),
        () => inspect(p.ref), p.ref === ref);
      box.append(b);
    }
    map.append(box);
    byId("caption").textContent = "显示 " + Math.min(500,parts.length) + " / " + parts.length + " 件";
  };
  const rank = p => p.ref === ref ? 4 : p.ref === focusRef ? 3 : peers.has(p.ref) ? 2 : changes.has(p.ref) ? 1 : 0;
  if (!located.length || located.length > 1800) return fallback();
  const xs = located.map(p => p.x), ys = located.map(p => p.y);
  const cx = (Math.min(...xs)+Math.max(...xs))/2, cy = (Math.min(...ys)+Math.max(...ys))/2;
  const scale = Math.min(620/Math.max(1, Math.max(...xs)-Math.min(...xs)), 236/Math.max(1, Math.max(...ys)-Math.min(...ys)));
  const pos = p => [360 + (p.x-cx)*scale, 160 - (p.y-cy)*scale];
  const board = svg("svg",{viewBox:"0 0 720 320",role:"group","aria-label":"器件中心位置和同网关系"});
  map.append(board);
  let edges = 0;
  const dense = located.length > 60;
  if (part?.x != null && part?.y != null) {
    const [x1,y1] = pos(part);
    for (const p of located) {
      if (!peers.has(p.ref) || edges >= 48) continue;
      const [x2,y2] = pos(p);
      board.append(svg("line",{x1,y1,x2,y2,stroke:"#70e4c2","stroke-width":dense ? 1 : 1.7,
        "stroke-dasharray":"5 5",opacity:dense ? .52 : .92}));
      edges++;
    }
  }
  const caption = (net ? net + " · " : "") + (edges ? "同网示意 " + edges + "/" + peers.size + " · " : "") +
    "已定位 " + located.length + "/" + parts.length + " 件";
  byId("caption").textContent = caption;
  for (const p of located.sort((a,b)=>rank(a)-rank(b))) {
    const [x,y] = pos(p), on = ref === p.ref, peer = peers.has(p.ref), chosen = p.ref === focusRef;
    const stroke = on ? "#ffbc73" : peer ? "#6ee7c0" : changes.has(p.ref) ? "#ffe1b5" : "#73a69f";
    const group = svg("g",{transform:"translate("+x+" "+y+")",role:"button",tabindex:0,
      "aria-label":"查看 " + p.ref + " 引脚"});
    group.append(svg("title",{},p.ref + " · " + p.device + " · " + p.x + ", " + p.y + " mil"));
    if (dense && !on && !chosen) {
      group.append(svg("circle",{r:peer || changes.has(p.ref) ? 5 : 3,fill:stroke,class:"outline"}));
    } else {
      const count = Object.keys(p.pins).length;
      const height = count > 4 ? 40 : 26, width = Math.min(94,Math.max(49,14 + 9*p.ref.length));
      const leads = Math.min(5,Math.ceil(count/2));
      if (on || chosen) group.append(svg("rect",{x:-width/2-8,y:-height/2-9,width:width+16,height:height+18,
        rx:9,fill:"none",stroke:chosen ? "white" : stroke,"stroke-dasharray":"4 3","stroke-width":1.5}));
      for (let n=0;n<leads;n++) for (const sign of [-1,1]) {
        if (sign === 1 && n+leads >= count) continue;
        group.append(svg("rect",{x:(n-(leads-1)/2)*9-2,y:sign===1?height/2:-height/2-5,
          rx:1,width:4,height:5,fill:stroke}));
      }
      group.append(svg("rect",{class:"outline",x:-width/2,y:-height/2,width,height,rx:5,
        stroke,"stroke-width":on || peer ? 2 : 1.3,fill:on ? "#ffbc73" : peer ? "#145848" : "#112e2c"}));
      const label = p.ref.length > 9 ? p.ref.slice(0,8) + "…" : p.ref;
      group.append(svg("text",{"text-anchor":"middle",y:5,"font-size":15,"font-weight":650,
        "font-family":"monospace",fill:on ? "#382409" : peer ? "#afffdf" : "#d4ece8"},label));
    }
    group.onclick = () => inspect(p.ref);
    group.onkeydown = event => {
      if (["Enter"," "].includes(event.key)) {event.preventDefault(); inspect(p.ref);}
    };
    board.append(group);
  }
}
function drawDetail() {
  const detail = byId("detail"), i = selected;
  detail.replaceChildren();
  if (!i) {
    detail.append($("h2", report.issues.length ? "请选择变更" : "声明的连接和器件信息一致"),
      $("p","点击任意器件，查看对应版本的全部引脚。","advice"));
    return;
  }
  const heading = $("div",null,"flex spread wrap");
  heading.append($("h2",keyOf(i) + "　" + i.label),$("span",
    i.pin ? "同网端点证据" : i.anchors ? "共同端点 " + i.anchors + " 个" : "器件属性","tiny"));
  const columns = $("div",null,"cols");
  for (const version of ["before","after"]) {
    const old = version === "before", group = old ? i.old : i.new;
    const cell = $("div",null,old ? "side" : "side new");
    const line = $("div",null,"flex spread wrap");
    line.append($("span",old ? "改版前" : "改版后","tiny"),$("b",valueOf(i,version)));
    cell.append(line);
    if (group) {
      const suffix = group.others > group.peers.length ? " 等 " + group.others + " 脚" : "";
      const text = group.peers.length ? group.peers.join("  ·  ") + suffix : "无其他同网端点";
      cell.append($("p",text,"peers mono"));
      const source = i[version + "_source"];
      if (source) {
        const rows = source.lines.slice(0,6).join("、");
        const rest = source.lines.length > 6 ? " 等 " + source.lines.length + " 条" : "";
        cell.append($("p",source.file + " · 第 " + rows + " 行" + rest,"tiny"));
      }
    } else if (i.anchors) {
      cell.append($("p","共 " + (old ? i.size_before : i.size_after) + " 个端点","peers"));
    }
    columns.append(cell);
  }
  const note = $("p",advice[i.kind],"advice");
  if (i.mate) {
    const mate = report.issues.find(r => r.ref === i.ref && r.pin === i.mate && r.mate === i.pin);
    if (mate) note.append(control("查看互换脚 " + keyOf(mate) + " ↗",()=>jump(mate)));
  }
  detail.append(heading, columns, note);
}
const chooser = byId("chooser");
chooser.hidden = cases.length < 2;
byId("local").hidden = !chooser.hidden;
cases.forEach((c,n) => chooser.add(new Option("0" + (n+1) + "  " + c.title, n)));
chooser.onchange = () => selectCase(Number(chooser.value));
byId("query").oninput = () => reset(filter,true);
for (const s of ["before","after"]) byId(s).onclick = () => {side=s; focusRef=null; drawBoard();};
selectCase(0);
