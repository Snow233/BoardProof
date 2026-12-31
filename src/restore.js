"use strict";
// Restore our own generated Markdown only. File contents cannot supply
// executable actions, selectors or board facts: rebuild those from the new
// report. Accept all selected records or leave the current selection intact.
function watchIssue(tracked,row) {
  const ref = row.before === null ? tracked.after_ref : tracked.before_ref;
  return {...row, ref, before_ref:tracked.before_ref, after_ref:tracked.after_ref,
    kind:"watch", label:"接口追踪", old:{others:row.lost,peers:row.removed},
    new:{others:row.gained,peers:row.added}};
}

function selectionFor(item,index,note="") {
  const fact = briefRecord(item,index);
  const label = item ? item.netName || endpoint(item.ref,item.pin) || "NET" : "";
  const name = (label ? label+" · " : "")+fact.type;
  return {name,fact,item,note};
}

function findProbe(fact,index) {
  const versions = index.board ? ["board"] : ["before","after"];
  for (const side of versions) {
    const entry = fact[side];
    if (!entry) continue;
    if (fact.type === "同名网络" && index[side].nets.has(entry.net)) {
      return probeFor(index,side,{net:entry.net});
    }
    const part = index[side].parts.get(entry.ref);
    if (!part) continue;
    if (fact.type === "器件实测") return probeFor(index,side,{ref:entry.ref});
    if (fact.type === "引脚实测" && typeof fact.pin==="string" && Object.hasOwn(part.pins,fact.pin)) {
      return probeFor(index,side,{ref:entry.ref,pin:fact.pin});
    }
  }
  return null;
}

function restoreReview(text,result,index,issues) {
  const match = /(?:^|\n)```json\n([\s\S]*?)\n```\s*$/.exec(text.replace(/\r\n/g,"\n"));
  const invalid = "请使用本版本直接保存的复核单或核对记录 Markdown，保留原始 JSON 区块。";
  if (!match) throw Error(invalid);
  let data;
  try {
    data = JSON.parse(match[1]);
    if (!Array.isArray(data?.evidence) || !data.evidence.length || match[1]!==briefJSON(data)) throw Error();
  } catch {
    throw Error(invalid);
  }
  if (JSON.stringify(data.summary)!==JSON.stringify(briefSummary(result))) {
    throw Error("板数据、检查方式或计数已变化。请打开对应版本的报告，核实选板和清单。");
  }
  const wanted = new Set(), ordered = [];
  for (const [n,row] of data.evidence.entries()) {
    const label = "E"+String(n+1).padStart(2,"0");
    if (row?.id!==label) throw Error(invalid);
    const {id,question="",...fact} = row;
    if (typeof question!=="string" || /[\r\n]/.test(question)) throw Error(invalid);
    const key = JSON.stringify(fact);
    if (wanted.has(key)) throw Error(label+" 重复选择了同一份证据。");
    wanted.add(key);
    ordered.push({id,key,fact,question});
  }
  const fresh = new Map();
  function consider(item) {
    const selection = selectionFor(item,index);
    const key = JSON.stringify(selection.fact);
    if (wanted.has(key)) fresh.set(key,selection);
  }
  consider(null);
  for (const item of issues) consider(item);
  if (result.watch) for (const row of result.watch.rows) consider(watchIssue(result.watch,row));
  const rows = new Map();
  for (const {id,key,fact,question} of ordered) {
    if (!fresh.has(key)) {
      const probe = findProbe(fact,index);
      if (probe) consider(probe);
    }
    const selection = fresh.get(key);
    if (!selection) throw Error(id+" 与本次证据不符。请核对原始文件名、行号、追踪位号和审批表。");
    rows.set(key,{...selection,note:question});
  }
  const packet = reviewPacket(result,rows.values());
  if (data.replies !== undefined) {
    if (!Array.isArray(data.replies)) throw Error(invalid);
    const array = data.replies.map(item=>[item?.id,item?.quote,item?.task,item?.step]);
    const reply = briefJSON(array);
    const checked = checkReply(packet,reply);
    if (!checked.ok || briefJSON({summary:packet.summary,evidence:packet.evidence,replies:checked.items})!==match[1]) {
      throw Error("回复与当前选中证据不符，请核实问题和回复版本。");
    }
    return {rows,reply};
  }
  if (briefJSON(packet)!==match[1]) throw Error(invalid);
  return {rows,reply:""};
}
