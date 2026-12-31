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
const keyOf = i => endpoint(i.ref, i.pin) || "NET";
const labelOf = i => i.kind === "part_removed" ? "已移除" : i.kind === "part_added" ? "已新增" : "";
function valueOf(i, side) {
  if (i.planned) {
    const seen = i.planned.observed[side];
    if (seen.state === "part_missing") return "无对应器件";
    if (seen.state === "pin_missing") return "无此脚";
    if (seen.state === "network") return seen.value + " · " + seen.count + " 个端点";
  }
  if (labelOf(i) && !i[side + "_ref"]) return "无此器件";
  if (i.unmatched_pins) return Object.keys(i.unmatched_pins).length + " 个单侧引脚";
  if (i[side] === "" && !i.pin) return "未填写";
  return diff(i[side]);
}
const advice = {
  swap:"按新器件的脚号，逐一核对主控端的信号。",
  detach:"新版没填网名。对照原理图，确认这只脚能否悬空。",
  attach:"这只脚原先留空。查手册，看它能不能接到这个网。",
  reroute:"先看原来接到哪只脚，再查新端点的信号和电压。",
  device:"对照两份手册的脚序、额定值，再查 BOM。",
  manufacturer:"核对 BOM 中的厂家、订货号和替代料审批记录。",
  manufacturer_part:"核对订货号的后缀，再查两份手册里的封装、脚序和额定值。",
  supplier:"查采购记录，确认新供应商对应的厂家和订货号。",
  supplier_part:"用新编号查供应商目录，核对厂家、完整型号和封装。",
  add_into_bom:"重新导出 BOM，检查该位号是否在列。是否贴装还要看装配要求。",
  footprint:"对照封装图，核实脚号、焊盘尺寸和装配方向。",
  value:"先看参数和单位，再核对采购清单。",
  identity:"同一位号的器件 ID 变了。先查是否换过器件或重新导出过工程。",
  placement:"先核对两版原点和封装锚点，再看器件能否对准外壳开孔和板边。",
  net_candidate:"共同端点不足，无法确定是否只改了名字。对照完整网表和外部端口。",
  net_rename:"板内端点没变。查一下外部端口、测试脚本和设计规则里还有没有旧网名。",
  ref_rename:"器件 ID 没变。查装配图、测试点说明和 BOM 里还有没有旧位号。",
  pin_added:"对照封装，核实新增的脚号和网络。",
  pin_removed:"新版找不到这只脚。查脚号是否改过，焊盘是否漏导。",
  part_removed:"先查删件记录，再看原先接到这个器件的网络。",
  part_added:"按 BOM 查新器件的型号和封装，逐脚核实网络。"
};
const syncAdvice = {
  one_side:"只有一侧有这条记录。核对位号和封装脚号，再查转 PCB 时是否排除了这个器件。",
  empty:"有一侧没填网名。先看图上的网络标签，再查最后一次更新 PCB 的记录。",
  members_changed:"比较下面减少和新增的引脚。若位号变过，先对照改名前后的编号。",
  reused:"同网端点一致，但另一侧也在用这个网名。检查两组网络标签是否互换。",
  singleton:"这个网只有一只脚。查外部端口、测试点和网络标签。",
  same_members:"两边的位号和脚号一一对应。核实外部接口和设计规则用的是哪个网名。"
};
let current, report, lint, entries, selected, side, filter, visible, pageStart;
const sideTitle = version => version === "board" ? "当前板" : report.sync
  ? version === "before" ? "原理图" : "PCB"
  : version === "before" ? "改版前" : "改版后";
const ruleLabels = new Map([
  ["unassigned-pin", "空网引脚"], ["singleton-net", "单端网络"],
  ["local-net", "局部网络"], ["shared-nc-net", "共用 NC 网络"],
  ["stale-nc", "NC 清单失效"], ["approved", "已确认 NC"]
]);
function reviewEntries() {
  if (!report.intent) return report.issues;
  const missing = report.intent.missing.map(item => {
    const {before,after} = item.observed;
    return {...item, planned:item, approval:"missing", severity:"missing",
      before:before.value, after:after.value, before_ref:before.ref, after_ref:after.ref};
  });
  return [...report.issues.filter(i=>i.approval === "unexpected"), ...missing,
    ...report.issues.filter(i=>i.approval !== "unexpected")];
}
const approvalText = {unexpected:"计划外",matched:"已匹配",missing:"未执行"};
function lintEntries() {
  const stale = new Map(lint.nc?.stale.map(row => [row.line, row]));
  const rows = lint.findings.map(item => {
    const kind = item.rule.split("/").pop(), record = stale.get(item.plan_source?.lines[0]);
    return {...item, kind, record, label:ruleLabels.get(kind) || kind, board_ref:item.ref,
      board:item.net, severity:item.severity === "info" ? "info" : "review"};
  });
  for (const item of lint.nc?.accepted || []) {
    rows.push({...item, record:item, label:ruleLabels.get("approved"), kind:"approved",
      board_ref:item.ref, board:"", severity:"approved"});
  }
  return rows;
}
function initLint() {
  const {counts, board} = lint;
  const pending = counts.warning + counts.error;
  const approved = lint.nc?.accepted.length || 0;
  document.title = "BoardProof · " + current.title;
  document.querySelector(".brand small").textContent = "单板检查";
  byId("query").placeholder = "搜索位号、网络、规则或留空理由";
  byId("query").setAttribute("aria-label","搜索检查记录");
  byId("context").textContent = [board.name, board.parts + " 个器件", counts.error + " 个错误",
    counts.warning + " 个警告", counts.info + " 个提示",
    ...(lint.nc ? ["已确认 NC " + approved + " 项", "失效 " + lint.nc.stale.length + " 项"] : [])].join(" · ");
  byId("verdict").textContent = lint.ok ? "严格检查通过" : "待核对 " + pending + " 项";
  byId("verdict").className = lint.ok ? "" : "warn";
  reset();
}
const selectCase = index => {
  current = cases[index];
  setFolded(false);
  catalog = makeCatalog(current);
  report = current.result;
  byId("brief").open = false;
  byId("replyBox").open = false;
  byId("restoreStatus").textContent = "";
  byId("briefItems").replaceChildren();
  refreshBrief();
  lint = report.lint;
  entries = lint ? lintEntries() : reviewEntries();
  const pair = byId("netPair");
  pair.hidden = true;
  pair.replaceChildren();
  pair.onchange = ()=>reset("same_members",true);
  document.body.classList.toggle("lint", Boolean(lint));
  byId("title").textContent = current.title;
  byId("guide").hidden = byId("guideActions").hidden = !current.guide;
  byId("command").hidden = true;
  byId("meta").open = !current.guide;
  if (current.guide) {
    const guide = current.guide;
    byId("step").textContent = "示例 " + (index+1) + " / " + cases.length;
    byId("tip").textContent = guide.tip;
    const command = byId("command"), replay = byId("replay");
    byId("expectedExit").textContent = "在仓库根目录运行，预期退出码 " + guide.exit;
    byId("commandText").textContent = guide.command;
    replay.setAttribute("aria-expanded","false");
    replay.onclick = ()=>{
      command.hidden = !command.hidden;
      replay.setAttribute("aria-expanded",String(!command.hidden));
    };
    byId("nextCase").textContent = index === cases.length-1 ? "回到首例" : "下一例 →";
    byId("nextCase").onclick = ()=>{
      navigateToCase((index+1)%cases.length);
    };
  }
  byId("revisionHelp").hidden = !!report.sync;
  byId("syncHelp").hidden = !report.sync;
  for (const id of ["intent","watch","impact","bom"]) {
    byId(id).hidden = true;
    byId(id).open = false;
  }
  if (lint) return initLint();
  document.title = "BoardProof · " + current.title;
  document.querySelector(".brand small").textContent = report.sync ? "图板核对" : "两版比较";
  byId("query").placeholder = "搜索位号、网络、型号或料号";
  byId("query").setAttribute("aria-label","搜索变更");
  for (const s of ["before","after"]) byId(s).textContent = sideTitle(s);
  const a = report.before, b = report.after;
  const count = k => a[k] === b[k] ? b[k] : a[k] + " → " + b[k];
  byId("context").textContent = count("parts") + " 个器件 · " + count("pins") + " 个引脚 · " +
    count("networks") + " 个网络 · ID 匹配 " + report.matched_by_id + " / " + report.matched +
    " · 同网引脚对减少 " + report.lost + "，新增 " + report.gained;
  byId("verdict").textContent = {review:"待核对 " + (report.changed_pins + report.review) + " 项",
    renamed:"仅改名 · 同网关系未变", unchanged:"未发现差异"}[report.verdict];
  byId("verdict").className = report.verdict === "review" ? "warn" : "";
  if (report.sync) {
    const s = report.sync;
    byId("context").textContent = "位号匹配 " + report.matched + " 件 · 一致 " + s.same +
      " 脚 · 网络不同 " + s.different + " 脚 · 仅原理图 " + s.only_schematic +
      " 脚 · 仅 PCB " + s.only_pcb + " 脚 · 未核对物料与实际布线";
    byId("verdict").textContent = s.ok ? "引脚网络一致" : "引脚网络不一致";
    const queue = report.sync_review;
    if (queue?.groups.length) {
      byId("context").append($("br"),$("span","优先核对 " + queue.priority +
        " 项 · 网名不同但端点相同 " + queue.same_members + " 脚，分 " + queue.groups.length + " 组 · 均须确认"));
    }
    if (s.editor) {
      byId("context").append($("br"),$("span","桌面交叉核对 · 原理图 " + s.editor.pages +
        " 页，PCB 焊盘与文件一致 " + s.editor.verified_pins + " 脚，已验证 " + s.editor.verified_files + " 个输入文件未变"));
    }
  }
  if (report.placement) {
    const p = report.placement;
    const same = p.unchanged.slice(0,8).join("、") + (p.unchanged.length>8 ? " 等 "+p.unchanged.length+" 件" : "");
    byId("context").append($("br"),$("span","关键件位置核对 " + p.checked.length + " 件 · 待核 " +
      (p.checked.length-p.unchanged.length) + " 件 · 未变化 " + (same || "无")));
  }
  const plan = report.intent, block = byId("intent");
  block.hidden = !plan;
  if (plan) {
    if (!plan.ok) {
      byId("verdict").textContent = "清单不符";
      byId("verdict").className = "warn";
    }
    block.className = plan.ok ? "" : "fail";
    block.open = Object.keys(plan.mismatches).length > 0;
    const differences = [plan.unexpected.length ? "计划外 "+plan.unexpected.length : "",
      plan.missing.length ? "未执行 "+plan.missing.length : "",
      Object.keys(plan.mismatches).length ? "范围不符" : ""].filter(Boolean);
    block.replaceChildren($("summary", ["变更单", "已匹配 "+plan.matched+"/"+plan.expected, ...differences].join("　")),
      $("p",(plan.ok ? "符合清单" : "清单不符") + (plan.bound ? "，已绑定版本摘要" : "，未绑定版本摘要"),"tiny"));
    for (const i of entries.filter(i => i.approval === "unexpected" || i.planned).slice(0,12)) {
      const item = i.planned || i;
      const text = approvalText[i.approval] + "　" + keyOf(item) + "  " + valueOf(item,"before") +
        " → " + valueOf(item,"after") + (i.planned ? " · 新版实际 " + valueOf(i,"after") : "");
      block.append(control(text, () => jump(i)));
    }
    if (plan.unexpected.length + plan.missing.length > 12) block.append($("p","更多差异请在下方按审批状态筛选。"));
    for (const [key,m] of Object.entries(plan.mismatches)) {
      block.append($("p", key + " 不符，预期 " + m.expected + "，实际 " + m.actual));
    }
  }
  const tracked = report.watch, watchBlock = byId("watch");
  watchBlock.hidden = !tracked;
  if (tracked) {
    const target = tracked.before_ref + (tracked.after_ref === tracked.before_ref ? "" : " → "+(tracked.after_ref || "已移除"));
    watchBlock.replaceChildren($("summary", "接口追踪　" + target + (tracked.rows.length ?
      " 有 " + tracked.rows.length + " 脚变化" : " 未检出引脚变化") + (tracked.identity_changed ? "　身份待核" : "")));
    watchBlock.open = !!tracked.rows.length;
    if (!tracked.rows.length) watchBlock.append($("p","核对 " + tracked.pins +
      " 个编号引脚，网络声明和同网端点均无变化。器件身份和位置需单独检查。","tiny"));
    for (const row of tracked.rows) {
      const issue = watchIssue(tracked,row);
      const line = control("", () => {
        choose(issue);
        line.setAttribute("aria-pressed","true");
        revealEvidence();
      },false);
      line.append($("b",keyOf(issue)), $("span",diff(row.before) + " → " + diff(row.after)),
        $("span","减少 " + row.lost + "，新增 " + row.gained,"tiny"));
      if (row.removed.length) line.append($("span","移除 " + row.removed.join("、"),"gone"));
      if (row.added.length) line.append($("span","新增 " + row.added.join("、"),"joined"));
      watchBlock.append(line);
    }
  }
  const impact = report.impact, impactBlock = byId("impact");
  impactBlock.hidden = !impact;
  if (impact) {
    const labels = {added:"新增网络", removed:"移除网络", rename:"网络改名",
      reroute:"网络改接", split:"网络拆分", merge:"网络合并",
      repartition:"网络重分配", modified:"网络成员变化"};
    impactBlock.replaceChildren($("summary", "全板网络影响　" + impact.changed + " 个区域"),
      $("p","区域内改接 " + impact.moved_endpoints + " 脚，移除 " + impact.removed_endpoints +
      " 个端点，新增 " + impact.added_endpoints + " 个端点。","tiny"));
    const changes = new Map(report.issues.filter(i=>i.pin).map(i=>[JSON.stringify([i.before_ref,i.pin]),i]));
    for (const row of impact.rows) {
      const before = row.before_nets.join("、") || "（无）";
      const after = row.after_nets.join("、") || "（无）";
      const flagText = {high_fanout:"高扇出",power_like:"疑似电源或地"};
      const flags = row.flags.length ? "　" + row.flags.map(x=>flagText[x] || x).join("、") : "";
      const line = $("p", (labels[row.kind] || row.kind) + "　" + before + " → " + after +
        "　两侧都有 " + row.retained + "，其中改接 " + row.moved + "，移除 " + row.removed + "，新增 " + row.added + flags);
      for (const move of row.moves) {
        const issue = changes.get(JSON.stringify([move.before_ref,move.pin]));
        const text = endpoint(move.before_ref,move.pin) + " " + move.before + " → " +
          endpoint(move.after_ref,move.pin) + " " + move.after;
        line.append($("br"), issue ? control(text,()=>jump(issue)) : $("span",text));
      }
      if (row.moved > row.moves.length) line.append($("span","　等 " + row.moved + " 脚"));
      for (const [key, title] of [["lost","减少"],["gained","新增"]]) {
        const labels = row[key+"_examples"].map(e=>e.net + " " + e.a + " ↔ " + e.b);
        if (labels.length) line.append($("br"),$("span","同网引脚对" + title + " " + row[key] + "，例如 " +
          labels.join("、"),key === "lost" ? "gone" : "joined"));
      }
      if (row.before_preview.length) line.append($("br"), $("span", "旧端点　" + row.before_preview.join("、")));
      if (row.after_preview.length) line.append($("br"), $("span", "新端点　" + row.after_preview.join("、")));
      impactBlock.append(line);
    }
  }
  const bom = report.bom, bomBlock = byId("bom");
  bomBlock.hidden = !bom;
  if (bom) {
    const total = bom.changes.length + bom.added.length + bom.removed.length;
    bomBlock.replaceChildren($("summary", "BOM 影响　" + (total ? total + " 件有变化" : "无变化")),
      $("p","属性变化 " + bom.changes.length + " 件，新增 " + bom.added.length + " 件，移除 " +
        bom.removed.length + " 件。" + bom.group_deltas.length + " 个物料组数量变化。采购和贴装数量请查导出的 BOM。","tiny"));
    const itemText = item => materialDescription(item) || "（未填写）";
    for (const row of bom.changes) {
      const line = $("p", "变化　" + row.before_ref + " → " + row.after_ref + "　" +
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
  const chooser = byId("netPair"), groups = report.sync_review?.groups;
  chooser.hidden = group!=="same_members" || !groups?.length;
  if (!chooser.hidden && !chooser.options.length) {
    const options = document.createDocumentFragment();
    options.append(new Option("全部 " + groups.length + " 组网络",""));
    groups.forEach((row,n)=>options.append(new Option(row.before + " → " + row.after + " · " + row.pins + " 脚",n)));
    chooser.append(options);
  }
  if (chooser.hidden) chooser.value = "";
  const pair = chooser.value === "" ? null : groups[Number(chooser.value)];
  const query = byId("query").value.toLowerCase().trim();
  const matches = v => String(v ?? "").toLowerCase().includes(query);
  visible = entries.filter(i => inReviewGroup(i,filter,pair) &&
    (!query || [keyOf(i),i.before_ref,i.after_ref,i.label,i.before,i.after,i.board,i.rule,i.message,
      i.planned?.before,i.planned?.after,approvalText[i.approval],i.record?.reason,i.record?.uid,i.uid,i.sync_hint?.label].some(matches) ||
      i.endpoints?.some(p => matches(endpoint(p.ref,p.pin)))));
  pageStart = 0;
  byId("rows").scrollTop = 0;
  byId("rows").scrollLeft = 0;
  choose(visible[0]);
}
function jump(i, previous) {
  if (!visible.includes(i)) reset();
  pageStart = reviewPage(visible.length,visible.indexOf(i)).start;
  choose(i,previous);
  byId("rows").querySelector('[aria-pressed=true]')?.scrollIntoView({block:"nearest",inline:"nearest"});
  revealEvidence();
}
function choose(i, previous) {
  selected = i;
  clearExplorer();
  side = chooseSide(i,lint,previous);
  byId("watch").querySelector('[aria-pressed=true]')?.setAttribute("aria-pressed","false");
  drawRows();
  drawBoard();
  drawDetail();
}
function drawRows() {
  const groups = lint ? [["all","全部",entries.length],["review","待核",lint.counts.error+lint.counts.warning],
    ["info","提示",lint.counts.info], ...(lint.nc ? [["approved","已确认",lint.nc.accepted.length]] : [])]
    : [["all","全部",entries.length],["change","引脚",report.changed_pins],
    ["review",report.sync ? "器件" : "待核",report.review],...(report.sync ? [] : [["info","改名",report.info]])];
  if (report.intent) groups.push(["unexpected","计划外",report.intent.unexpected.length],
    ["missing","未执行",report.intent.missing.length],["matched","已匹配",report.intent.matched]);
  const queue = report.sync_review;
  if (queue?.same_members) {
    if (queue.priority) groups.push(["priority","优先核对",queue.priority]);
    groups.push(["same_members","端点相同",queue.same_members]);
  }
  const buttons = groups.map(([id,label,n]) => control(label + " " + n, () => {
    reset(id,true);
    byId("filters").querySelector('[aria-pressed=true]')?.focus({preventScroll:true});
  }, id === filter));
  if (report.intent) buttons.splice(4,0,$("span",null,"filterBreak"));
  if (queue?.same_members) buttons.splice(3,0,$("span",null,"filterBreak"));
  byId("filters").replaceChildren(...buttons);
  byId("count").textContent = visible.length + " / " + entries.length + " 项";
  const list = byId("rows"), frag = document.createDocumentFragment();
  const page = reviewPage(visible.length,pageStart);
  for (const i of visible.slice(page.start,page.end)) {
    const button = control("", () => {
      choose(i);
      byId("rows").querySelector('[aria-pressed=true]')?.focus({preventScroll:true});
      revealEvidence();
    }, i === selected && !probe);
    button.className = "row";
    const head = $("div",null,"flex spread");
    const status = i.approval ? approvalText[i.approval] + " · " : "";
    head.append($("b",keyOf(i)), $("span",status + i.label,"badge " + (i.approval || i.severity)));
    const summary = lint ? i.record?.reason || i.message : i.placement ? i.placement.summary : i.planned
      ? "预期 " + valueOf(i.planned,"after") + " · 实际 " + valueOf(i,"after")
      : valueOf(i,"before") + " → " + valueOf(i,"after");
    button.append(head, $("p",summary));
    if (i.sync_hint && i.pin) {
      const h = i.sync_hint;
      const delta = h.lost || h.gained ? " · 减少 " + h.lost + "，新增 " + h.gained : "";
      button.append($("p",h.label + delta,h.reason==="same_members" ? "syncNote same" : "syncNote"));
    }
    const evidence = i.after_source || i.source || i.before_source || i.plan_source;
    if (evidence) {
      const source = i.after_source ? sideTitle("after") : i.before_source ? sideTitle("before") : "";
      button.append($("span",source + " " + evidence.file + " · 第 " + evidence.lines[0] + " 行","recordRef"));
    }
    frag.append(button);
  }
  if (!visible.length) {
    const message = lint ? (entries.length ? "没有匹配的检查记录" : "未发现静态检查问题")
      : (entries.length ? "没有匹配的变更" : report.intent?.ok === false ? "请核对上方清单不符字段"
        : report.sync ? "引脚网络一致" : "这两版未检出差异");
    frag.append($("p", message, "empty"));
  }
  list.replaceChildren(frag);
  drawPageLinks(page);
}
function inspect(ref) {
  openProbe(side,{ref});
}
// A locator, not a footprint renderer. Keep the centre on the source anchor
// and the label upright. Limit decorative leads, even for high-pin-count ICs.
function drawAnchor(group,p,stroke,on,peer,chosen) {
  const count = Object.keys(p.pins).length;
  const header = /^(?:HDR|PinHeader)[-_ ]/i.test(p.footprint);
  const passive = count === 2 && /^[RC]\d/i.test(p.footprint);
  const chip = !header && count > 4;
  const label = p.ref.length > 9 ? p.ref.slice(0,8) + "…" : p.ref;
  const width = Math.max(header ? 66 : chip ? 56 : 48, 12 + 10*label.length);
  const height = header ? 44 : chip ? 42 : 28;
  const l = -width/2, t = -height/2;
  const ink = on ? "#37220c" : peer ? "#b9fff4" : "#e6efff";
  const fill = on ? "#ffb452" : peer ? "#104449" : "#1e3456";
  const pin = (x,y,w,h) => group.append(svg("rect",{x,y,width:w,height:h,rx:1.1,fill:stroke}));
  if (on) {
    const a = width/2+(passive ? 13 : 9), b = height/2+(chip ? 15 : 9);
    const d = [-1,1].flatMap(s=>[-1,1].map(v=>
      "M "+(s*(a-10))+" "+(v*b)+" h "+(s*10)+" v "+(-v*10))).join(" ");
    group.append(svg("path",{d,fill:"none",stroke:chosen ? "white" : stroke,"stroke-width":2.5}));
  }
  if (passive) {
    pin(l-5,t+2,7,height-4);
    pin(-l-2,t+2,7,height-4);
  } else if (!header) {
    const leads = Math.min(5,Math.ceil(count/2));
    for (let n=0;n<leads;n++) {
      const x = (n-(leads-1)/2)*10-2.5;
      pin(x,t-6,5,7);
      if (n+leads<count) pin(x,-t-1,5,7);
    }
  }
  group.append(svg("rect",{class:"outline",x:l,y:t,width,height,rx:passive ? 2 : 4,
    stroke,"stroke-width":on || peer ? 2.2 : 1.5,fill}));
  if (header) {
    const holes = Math.min(6,count);
    for (let n=0;n<holes;n++) {
      group.append(svg("circle",{cx:(n-(holes-1)/2)*10,cy:12,r:3,fill:"#101e35",stroke:ink}));
    }
  }
  if (chip) group.append(svg("circle",{cx:l+7,cy:t+7,r:2.2,fill:ink}));
  group.append(svg("text",{"text-anchor":"middle",y:header ? -1 : 6,"font-size":17,"font-weight":650,
    "font-family":"monospace",fill:ink},label));
}
function drawBoard(keepPins=false) {
  const i = probe || selected, parts = current[side].parts;
  byId("scopeLabel").textContent = sideTitle(side);
  if (!byId("matches").hidden) findOnBoard();
  const key = side + "_ref", ref = i?.[key], part = catalog[side].parts.get(ref);
  const net = i && (lint || i.pin || i.anchors || i.netName) ? i[side] : null;
  const peers = new Set((catalog[side].nets.get(net) || []).map(p=>p.ref));
  peers.delete(ref);
  const changes = new Set();
  for (const item of entries) {
    if (item.planned || (lint && item.severity !== "review")) continue;
    if (item[key]) changes.add(item[key]);
    for (const p of item.endpoints || []) changes.add(p.ref);
  }
  const located = parts.filter(p => p.x != null && p.y != null);
  const map = byId("map");
  map.replaceChildren();
  for (const s of ["before","after"]) byId(s).setAttribute("aria-pressed",String(side === s));
  byId("mapTitle").textContent = located.length ? "器件位置" : "器件列表";
  const inspected = part;
  byId("coord").textContent = inspected?.x != null && inspected?.y != null
    ? inspected.ref + "  (" + inspected.x + ", " + inspected.y + ") mil" : current[side].name;
  const inventory = byId("inventory");
  inventory.hidden = !inspected || !!(probe && !probe.pin);
  inventory.open = keepPins && !inventory.hidden && inventory.open;
  if (!inventory.hidden) {
    inventory.querySelector("summary").textContent = [inspected.ref,inspected.device,inspected.value,
      inspected.footprint,(lint ? "" : sideTitle(side)) + "全部引脚"].filter(Boolean).join(" · ");
    listPins(byId("inventoryPins"),side,inspected);
  }
  const fallback = () => {
    map.append($("p",located.length ? "器件过多，切换到位号列表" : "网表无位置坐标，按位号查看","empty"));
    const box = $("div",null,"pages");
    const sorted = [...parts].sort((p,q)=>rank(q)-rank(p) || collator.compare(p.ref,q.ref));
    paged(box, sorted, p => control(p.ref + (peers.has(p.ref) ? " · 同网" : changes.has(p.ref)
      ? (lint ? " · 待核" : " · 变更") : ""), ()=>inspect(p.ref), p.ref === ref), 48, "fallback");
    map.append(box);
    byId("caption").textContent = (net ? net + " · " : "") + "共 " + parts.length + " 件 · 可在上方查找全部器件";
  };
  const rank = p => p.ref === ref ? 4 : peers.has(p.ref) ? 2 : changes.has(p.ref) ? 1 : 0;
  if (!located.length || located.length > 1800) return fallback();
  // Fit both anchor positions on the same scale across revision switches.
  // Other components may move too, so use both boards' extents when feasible.
  const moved = i?.placement?.flags.includes("moved");
  const other = side==="before" ? "after" : "before";
  const bounds = located.slice();
  if (moved) {
    const alt = i.placement[other];
    bounds.push({x:alt.x_mil,y:alt.y_mil});
    if (current[other].parts.length<=1800) {
      bounds.push(...current[other].parts.filter(p=>p.x != null && p.y != null));
    }
  }
  const xs = bounds.map(p => p.x), ys = bounds.map(p => p.y);
  const cx = (Math.min(...xs)+Math.max(...xs))/2, cy = (Math.min(...ys)+Math.max(...ys))/2;
  const scale = Math.min(598/Math.max(1, Math.max(...xs)-Math.min(...xs)), 224/Math.max(1, Math.max(...ys)-Math.min(...ys)));
  const pos = p => [360 + (p.x-cx)*scale, 160 - (p.y-cy)*scale];
  const board = svg("svg",{viewBox:"0 0 720 320",role:"group","aria-label":"器件锚点位置和同网关系"});
  map.append(board);
  let edges = 0;
  const dense = located.length > 60;
  if (part?.x != null && part?.y != null) {
    const [x1,y1] = pos(part);
    for (const p of located) {
      if (!peers.has(p.ref) || edges >= 48) continue;
      const [x2,y2] = pos(p);
      board.append(svg("line",{x1,y1,x2,y2,stroke:"#65e4cf","stroke-width":dense ? 1 : 1.7,
        "stroke-dasharray":"5 5",opacity:dense ? .52 : .92}));
      edges++;
    }
  }
  const caption = (net ? net + " · " : "") + (edges ? "同网示意 " + edges + "/" + peers.size + " · " : "") +
    "已定位 " + located.length + "/" + parts.length + " 件";
  byId("caption").textContent = caption + (part && (part.x == null || part.y == null)
    ? " · 当前器件无坐标" : located.length < parts.length ? " · 无坐标器件可在上方查找" : "");
  const alt = moved && i.placement[other];
  const [ox,oy] = moved ? pos({x:alt.x_mil,y:alt.y_mil}) : [0,0];
  for (const p of located.sort((a,b)=>rank(a)-rank(b))) {
    const [x,y] = pos(p), on = ref === p.ref, peer = peers.has(p.ref), chosen = !!probe && on;
    const stroke = on ? "#ffb452" : peer ? "#65e4cf" : changes.has(p.ref) ? "#ffcc9d" : "#8faedd";
    const group = svg("g",{transform:"translate("+x+" "+y+")",role:"button",tabindex:0,
      "aria-label":"查看 " + p.ref + " 引脚"});
    group.append(svg("title",{},p.ref + " · " + p.device + " · " + p.x + ", " + p.y + " mil"));
    if (moved && on && Math.hypot(ox-x,oy-y)>24) {
      // Use point markers for displacement. A full component glyph can hide
      // the second anchor, especially for small moves on a long board.
      const horizontal = Math.abs(ox-x)>=Math.abs(oy-y), paint = "#ffb452";
      const label = p.ref.length>8 ? p.ref.slice(0,7)+"…" : p.ref;
      const width = Math.max(43,10*label.length+12);
      const dx = horizontal ? 0 : (width/2+17)*(x<360 ? 1 : -1);
      const dy = horizontal ? (y<160 ? 31 : -31) : 0;
      group.append(svg("line",{x1:0,y1:0,x2:ox-x,y2:oy-y,stroke:paint,"stroke-width":2.5,"pointer-events":"none"}),
        svg("circle",{cx:ox-x,cy:oy-y,r:9,fill:"#101e35",stroke:paint,"stroke-width":2.5,
          "pointer-events":"none"}),
        svg("circle",{r:11,fill:paint,stroke:"#fff5d9","stroke-width":1.5,class:"outline"}),
        svg("rect",{x:dx-width/2,y:dy-12,width,height:24,rx:5,fill:paint}),
        svg("text",{x:dx,y:dy+6,"text-anchor":"middle","font-size":17,"font-weight":650,
          "font-family":"monospace",fill:"#382409"},label));
      byId("caption").textContent = "空心圆为"+sideTitle(other)+"锚点 · 位移 "+i.placement.distance_mm+" mm";
    } else if (dense && !on && !chosen) {
      group.append(svg("circle",{r:peer || changes.has(p.ref) ? 5 : 3,fill:stroke,class:"outline"}));
    } else {
      if (moved && on) byId("caption").textContent = "位移 "+i.placement.distance_mm+
        " mm · 两版锚点在当前比例下接近或重叠";
      drawAnchor(group,p,stroke,on,peer,chosen);
    }
    group.onclick = () => inspect(p.ref);
    group.onkeydown = event => {
      if (["Enter"," "].includes(event.key)) {event.preventDefault(); inspect(p.ref);}
    };
    board.append(group);
  }
}
function drawLintDetail(detail, i) {
  if (!i) {
    detail.append($("h2",entries.length ? "当前筛选没有匹配项" : "未发现静态检查问题"),
      $("p","点选器件可查看全部引脚。此检查仅核对网络声明，不能确认实际布线导通。","advice"));
    return;
  }
  const parts = current.board.parts, part = parts.find(p => p.ref === i.ref);
  const heading = $("div",null,"flex spread wrap");
  heading.append($("h2",keyOf(i) + "　" + i.label),
    $("span",part ? [part.device,part.value,part.footprint].filter(Boolean).join(" · ") : "位号不存在","tiny"));
  const cols = $("div",null,"cols");
  const cell = (label,value,description,cls="") => {
    const box = $("div",null,"side " + cls);
    box.append($("span",label,"tiny"),$("b",value),$("p",description));
    cols.append(box);
  };
  if (i.record) {
    cell("清单要求","留空",i.record.reason);
  }
  const state = !part ? "无此器件" : i.pin && !Object.hasOwn(part.pins,i.pin) ? "无此引脚"
    : i.board || "未分配网络";
  cell("当前声明",state,i.message || "位号、脚号、器件 UID 和空网状态均与清单一致。",
    i.severity === "review" ? "alert" : "new");
  if (!i.record) {
    const notes = {
      "unassigned-pin":"先查原理图和器件手册。" + (part?.uid ?
        "若确实要留空，把位号、脚号和 UID 记入 NC 清单。" : "这只器件没有稳定 UID，不能用 NC 清单确认。"),
      "singleton-net":"查另一端的网名是否拼错。测试点或连接器引出也可能只有一个端点。",
      "local-net":"这个网只连到同一器件。若还接到别处，检查另一端的网名。",
      "shared-nc-net":"检查这些脚能否相连。把多个预留脚都标成同一个网名，会把它们归到同一个网。"
    };
    cols.append($("p",notes[i.kind] || "回到 EDA 查看这只脚的网名。","advice"));
  }
  detail.append(heading,cols);
  if (part && i.board) listPeers(detail,"board",i.board,i.ref,i.pin,true);
  const trace = $("div",null,"trace tiny mono");
  if (part) trace.append($("span", part.uid ? "UID " + part.uid : "无器件 UID，无法登记 NC"));
  if (i.record && part?.uid !== i.record.uid) trace.append($("span","清单 UID " + i.record.uid));
  const source = i.source, plan = i.plan_source;
  if (source && (!plan || source.file !== plan.file)) {
    trace.append($("span",source.file + " · 第 " + source.lines.join("、") + " 行"));
  }
  if (plan) trace.append($("span","清单 " + plan.file + " · 第 " + plan.lines[0] + " 行"));
  detail.append(trace);
}
function drawDetail() {
  drawEvidence();
  markSide();
  briefAction(byId("detail"),probe || selected);
  reviewTurns(byId("detail"));
}
function drawEvidence() {
  const detail = byId("detail"), i = selected;
  detail.replaceChildren();
  if (probe) return drawProbe(detail);
  if (lint) return drawLintDetail(detail,i);
  if (!i) {
    detail.append($("h2", entries.length ? "请选择变更" : report.intent?.ok === false ? "清单字段与本次实际结果不符"
      : report.sync ? "位号、脚号和网名一致" : "声明的连接和器件信息一致"),
      $("p","点击任意器件，查看对应版本的全部引脚。","advice"));
    return;
  }
  const heading = $("div",null,"flex spread wrap");
  heading.append($("h2",keyOf(i) + "　" + i.label));
  if (i.approval) heading.append($("span",approvalText[i.approval],"badge " + i.approval));
  else if (i.anchors) heading.append($("span","共同端点 " + i.anchors + " 个","tiny"));
  const columns = $("div",null,"cols");
  for (const version of ["before","after"]) {
    const old = version === "before", group = old ? i.old : i.new;
    const cell = $("div",null,"side");
    cell.dataset.side = version;
    const line = $("div",null,"flex spread wrap");
    let versionLabel = sideTitle(version);
    if ((i.kind === "watch" || i.planned || i.placement) && i[version+"_ref"]) versionLabel += " · " + endpoint(i[version+"_ref"], i.pin);
    line.append($("span",versionLabel,"tiny"));
    cell.append(line);
    const pose = i.placement?.[version];
    if (pose) {
      const surface = pose.layer_id === 1 ? "顶面" : "底面";
      line.append($("b",surface + " · " + pose.angle_deg + "°"));
      cell.append($("p","(" + pose.x_mil + ", " + pose.y_mil + ") mil","peers mono"));
      if (!old && i.placement.flags.includes("identity")) cell.append($("p","同位号新 ID","badge review"));
    } else line.append($("b",valueOf(i,version)));
    if (i.sync_hint && (old ? i.sync_hint.lost : i.sync_hint.gained)) {
      cell.append($("p","另有 " + group.others + " 脚同网","peers"));
    } else if (group) {
      const suffix = group.others > group.peers.length ? " 等 " + group.others + " 脚" : "";
      let text = group.peers.length ? group.peers.join("  ·  ") + suffix : "无其他同网端点";
      if (i.kind === "watch") {
        text = (old ? "移除 " : "新增 ") + group.others + " 个" +
          (group.peers.length ? "　" + group.peers.join(" · ") + (suffix ? " …" : "") : "");
      }
      cell.append($("p",text,"peers mono"));
    } else if (i.anchors && !i.planned) {
      cell.append($("p","共 " + (old ? i.size_before : i.size_after) + " 个端点","peers"));
    }
    const source = i[version + "_source"];
    if (source) {
      const rows = source.lines.slice(0,6).join("、");
      const rest = source.lines.length > 6 ? " 等 " + source.lines.length + " 条" : "";
      cell.append($("p",source.file + " · 第 " + rows + " 行" + rest,"tiny"));
    }
    if (i.pin || i.anchors) listPeers(cell,version,i[version],i[version+"_ref"],i.pin,false,i);
    if (i.unmatched_pins && i[version+"_ref"]) {
      const pins = $("div");
      listPins(pins,version,catalog[version].parts.get(i[version+"_ref"]));
      cell.append(pins);
    }
    columns.append(cell);
  }
  const note = $("p",advice[i.kind],"advice");
  if (i.placement) note.prepend($("b",i.placement.summary + "。"),$("br"));
  if (report.sync) {
    note.textContent = syncAdvice[i.sync_hint?.reason] || (i.pin
      ? "对照脚号和网名，查 PCB 是否漏更新。若只是改名，还要查外部引用。"
      : "只在一侧找到了这个器件。检查选择的图纸、位号和转 PCB 设置。");
  }
  if (i.kind === "watch") {
    note.textContent = i.before === i.after
      ? "网名没变。对照移除和新增的引脚，看另一端接到了哪里。"
      : "按接口定义核对两版网名，再看移除和新增的引脚。";
  }
  if (i.planned) {
    note.textContent = "变更单写的是 " + valueOf(i.planned,"before") + " → " + valueOf(i.planned,"after") +
      "。实际记录与这项要求不符。" +
      (i.identity_changed ? " 器件 ID 变了，原审批不再适用。" : " 先核对版本和位号。");
  }
  if (i.plan_source) note.append($("span","　清单 " + i.plan_source.file + " · 第 " + i.plan_source.lines[0] + " 行"));
  if (i.mate && !i.planned) {
    const mate = report.issues.find(r => r.ref === i.ref && r.pin === i.mate && r.mate === i.pin);
    if (mate) note.append(control("查看互换脚 " + keyOf(mate) + " ↗",()=>jump(mate)));
  }
  detail.append(heading, columns, note);
}
const chooser = byId("chooser");
chooser.hidden = cases.length < 2;
byId("local").hidden = !chooser.hidden;
cases.forEach((c,n) => chooser.add(new Option(String(n+1).padStart(2,"0") + "  " + c.title, n)));
function navigateToCase(index) {
  if (cases[index].guide) {
    const target = "#case-"+(index+1);
    if (location.hash !== target) {
      location.hash = target;
      return;
    }
  }
  chooser.value = String(index);
  selectCase(index);
  window.scrollTo(0,0);
}
chooser.onchange = () => navigateToCase(Number(chooser.value));
byId("query").oninput = () => reset(filter,true);
bindExplorer();
bindBrief();
byId("foldMap").onclick = () => {
  setFolded(!byId("map").hidden);
  revealEvidence(true);
};
for (const s of ["before","after"]) byId(s).onclick = () => {
  if (s !== side) {
    side = s;
    drawBoard(true);
    // Both versions are already visible. Replacing them here would discard
    // expanded peer lists, network searches and the current page of a probe.
    markSide();
  }
  revealEvidence(true);
};
function openLinkedCase() {
  const match = /^#case-([1-9]\d*)$/.exec(location.hash);
  const index = match && Number(match[1])<=cases.length ? Number(match[1])-1 : 0;
  chooser.value = String(index);
  selectCase(index);
  window.scrollTo(0,0);
}
if (cases.length>1 && cases.every(c=>c.guide)) {
  openLinkedCase();
  window.addEventListener("hashchange",openLinkedCase);
} else selectCase(0);
// Signal readiness only after first render. A sandboxed iframe load could
// otherwise signal a blank page. User-selected exports use a dedicated port.
if (location.href === "about:srcdoc" && window.parent !== window) {
  document.querySelector("header").hidden = true;
  connectWorkbench();
}
