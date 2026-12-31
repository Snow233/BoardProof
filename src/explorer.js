"use strict";
// A probe is transient. Leaving it restores the selected review and its filters.
let catalog, probe, savedSide, trail = [];
const pageSize = 16;
const kindText = {part:"器件",pin:"引脚",net:"网络"};

function paged(box, items, renderItem, size=pageSize, className="links") {
  let offset = 0;
  function draw() {
    const list = $("div",null,className);
    for (const row of items.slice(offset,offset+size)) list.append(renderItem(row));
    box.replaceChildren(list);
    if (items.length <= size) return;
    const page = $("div",null,"pager flex spread");
    const previous = control("上一页",()=>{offset -= size; draw();});
    const next = control("下一页",()=>{offset += size; draw();});
    previous.disabled = offset === 0;
    next.disabled = offset+size >= items.length;
    page.append(previous,$("span",(offset+1)+"–"+Math.min(items.length,offset+size)+" / "+items.length),next);
    box.append(page);
  }
  draw();
}

function closeResults() {
  byId("matches").hidden = true;
  byId("browse").setAttribute("aria-expanded","false");
}
function clearExplorer() {
  probe = null;
  trail = [];
  savedSide = null;
  byId("lookup").value = "";
  byId("scope").value = "all";
  closeResults();
}
function findOnBoard() {
  const result = byId("matches");
  const hits = findRecords(catalog[side],byId("lookup").value,byId("scope").value);
  const page = $("div"), header = $("div",null,"flex spread");
  header.append($("span",sideTitle(side) + " · " + hits.length + " 条结果","tiny"),
    control("收起",closeResults));
  result.replaceChildren(header,page);
  result.hidden = false;
  byId("browse").setAttribute("aria-expanded","true");
  if (!hits.length) {
    page.append($("p",lint ? "没有匹配项，试试其他名称或分类。" : "没有匹配项，试试切换版本或分类。","empty"));
    return;
  }
  paged(page,hits,row=>{
    const button = control("",()=>openProbe(side,row));
    button.append($("span",kindText[row.kind],"type"),$("b",row.name),$("span",row.hint,"tiny"));
    return button;
  },8,"hits");
}

function openProbe(version, row) {
  if (probe) {
    trail.push([probe,side]);
    if (trail.length>32) trail.shift();
  } else savedSide = side;
  probe = probeFor(catalog,version,row);
  side = version;
  closeResults();
  paintProbe();
}
function paintProbe() {
  drawRows();
  drawBoard();
  drawDetail();
  byId("detail").scrollIntoView({block:"nearest"});
}
function returnReview() {
  side = savedSide || side;
  clearExplorer();
  paintProbe();
}

function pinButtons(out, version, rows, includeNet=false) {
  paged(out,rows,p=>{
    const label = endpoint(p.ref,p.pin) + (includeNet ? " · " + diff(p.net) : "");
    const button = control(label,()=>openProbe(version,p));
    const source = pinLines(catalog[version],p.ref,p.pin);
    if (source) button.title = source.file + " · 第 " + source.lines.join("、") + " 行";
    return button;
  });
}
function listPins(container, version, part) {
  const rows = Object.keys(part.pins).sort(collator.compare).map(pin=>({ref:part.ref,pin,net:part.pins[pin]}));
  pinButtons(container,version,rows,true);
}
function listPeers(cell, version, net, ref, pin, expanded=false, issue=null) {
  if (!net) return;
  const members = catalog[version].nets.get(net) || [];
  const rows = members.filter(p=>!(p.ref === ref && p.pin === pin));
  if (!rows.length) {
    if (expanded) cell.append($("p","无其他同网端点","tiny advice"));
    return;
  }
  if (issue?.sync_hint?.[version==="before" ? "lost" : "gained"]) {
    const delta = syncPeerChanges(catalog,issue,version,rows);
    const change = version==="before" ? "减少的同网引脚" : "新增的同网引脚";
    peerList(cell,version,delta,change,true,change);
    if (delta.length===rows.length) return;
  }
  const label = pin ? "其他同网引脚" : "全部网络端点";
  peerList(cell,version,rows,label,expanded);
}
function peerList(cell, version, rows, label, expanded, searchLabel="同网引脚") {
  const list = $("details",null,"peerlist");
  list.append($("summary",label + " · " + rows.length + " 个"));
  const out = $("div");
  if (rows.length > pageSize) {
    const search = $("input");
    search.type = "search";
    search.placeholder = "在此网络查找位号或引脚";
    search.setAttribute("aria-label",sideTitle(version)+searchLabel+"筛选");
    search.oninput = () => {
      const q = search.value.trim().toLowerCase();
      const found = rows.filter(p=>[endpoint(p.ref,p.pin),p.ref+"."+p.pin].some(k=>k.toLowerCase().includes(q)));
      if (!found.length) out.replaceChildren($("p","未找到引脚","tiny"));
      else pinButtons(out,version,found);
    };
    list.append(search);
  }
  list.append(out);
  pinButtons(out,version,rows);
  list.open = expanded;
  cell.append(list);
}

function drawProbe(detail) {
  const i = probe, header = $("div",null,"flex spread wrap");
  const name = i.ref ? endpoint(i.ref,i.pin) : i.netName;
  const nav = $("div",null,"flex wrap");
  if (trail.length) nav.append(control("上一个位置",()=>{[probe,side] = trail.pop(); paintProbe();}));
  nav.append(control("返回审查",returnReview));
  header.append($("h2",(i.netName ? "同名网络" : i.pin ? "引脚" : "器件") + " · " + name),nav);
  const cols = $("div",null,"cols" + (lint ? " singleCol" : ""));
  for (const version of lint ? ["board"] : ["before","after"]) {
    const ref = i[version+"_ref"], part = catalog[version].parts.get(ref);
    const box = $("section",null,"side");
    if (!lint) box.dataset.side = version;
    const head = $("div",null,"flex spread wrap");
    head.append($("span",sideTitle(version) + (ref ? " · " + endpoint(ref,i.pin) : ""),"tiny"));
    const net = i[version];
    if (i.netName) head.append($("b",net || "无同名网络"));
    else if (!part) head.append($("b","无对应器件"));
    else head.append($("b",i.pin ? diff(net) : part.ref));
    box.append(head);
    if (part) {
      box.append($("p",materialDescription(part),"peers"));
      const evidence = pinLines(catalog[version],ref,i.pin);
      if (evidence) box.append($("p",evidence.file + " · 第 " + evidence.lines.join("、") + " 行","tiny mono"));
      if (!i.pin) {
        const pins = $("div");
        listPins(pins,version,part);
        box.append(pins);
      }
    }
    if (net) listPeers(box,version,net,ref,i.pin,true);
    cols.append(box);
  }
  detail.append(header,cols);
  const related = entries.filter(item => {
    if (i.netName) return !!(item.pin || item.anchors || lint) &&
      [item.before,item.after,item.board].includes(i.netName);
    const ref = i[i.origin+"_ref"];
    const direct = item[i.origin+"_ref"] === ref && (!i.pin || !item.pin || item.pin === i.pin);
    return direct || item.endpoints?.some(p => p.ref === ref && (!i.pin || p.pin === i.pin));
  });
  if (related.length) {
    const actions = $("div");
    paged(actions,related,item=>control(keyOf(item)+" · "+(approvalText[item.approval] || item.label),
      ()=>jump(item)),6);
    detail.append($("p","关联审查记录 · " + related.length,"tiny advice"), actions);
  }
  if (i.netName && !lint) detail.append($("p","按相同网名分别列出两侧端点。改名或拆分请结合变更清单核对。","tiny advice"));
  if (i.ref && !i.pin && (lint ? ["board"] : ["before","after"]).some(s=>{
    const part = catalog[s].parts.get(i[s+"_ref"]);
    return part && Array.from(sourcingTitles.keys()).some(k=>part[k]);
  })) detail.append($("p","器件复核单不附加采购字段。需要复核某一料号变化时，请单独选择该条变更。","tiny advice"));
  if (!lint && !report.sync && i.before_ref && i.after_ref) {
    const a = catalog.before.parts.get(i.before_ref), b = catalog.after.parts.get(i.after_ref);
    if (a.uid && b.uid && a.uid !== b.uid) detail.append($("p","同位号的器件 ID 不同，需复核器件身份。","advice gone"));
  }
}

function bindExplorer() {
  byId("browse").onclick = ()=>byId("matches").hidden ? findOnBoard() : closeResults();
  byId("scope").onchange = findOnBoard;
  byId("lookup").oninput = findOnBoard;
  byId("lookup").onkeydown = event => {
    if (event.key === "Escape") closeResults();
    if (event.key === "Enter") {
      event.preventDefault();
      const hits = findRecords(catalog[side],byId("lookup").value,byId("scope").value);
      if (hits.length === 1) openProbe(side,hits[0]);
      else findOnBoard();
    }
  };
}
