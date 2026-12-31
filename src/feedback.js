"use strict";
// These functions operate only on the selected subset. A small change marker
// catches stale replies after renumbering or editing a question. It is NOT an
// authentication mechanism. The readable quote itself is checked verbatim.
const reviewTasks = ["核对手册","回查图纸","核实实物","补充审批","检查工程"];
const maxReplyLength = 1024*1024;

// The Markdown code fence escapes characters such as angle brackets. Editing
// happens in a textarea, so use compact JSON if the escaped version would
// hit the paste limit when reopening an otherwise valid answer.
function editableReply(array) {
  const formatted = briefJSON(array);
  return formatted.length<=maxReplyLength ? formatted : JSON.stringify(array);
}
function reviewMarker(summary, row) {
  const text = JSON.stringify([summary,row]);
  let value = 2166136261;
  for (let i=0;i<text.length;i++) value = Math.imul(value ^ text.charCodeAt(i),16777619);
  return (value >>> 0).toString(16).padStart(8,"0");
}
function citation(summary, row, previous=false) {
  function short(value) {
    if (value === null) return "无此脚";
    if (value === undefined) return "无记录";
    if (value === "") return row.pin ? "空网" : "未填写";
    if (typeof value !== "object") return JSON.stringify(value);
    if (value.missing_part || value.state === "part_missing") return "无此器件";
    if (value.state === "pin_missing") return "无此脚";
    if (!previous && value.state === "network") return short(value.value)+" · "+value.count+" 个端点";
    if (value.state) return short(value.value);
    if (!previous && value.endpoints !== undefined) {
      return value.endpoints ? short(value.net)+" · "+value.endpoints+" 个端点" : "无同名网络";
    }
    if (value.net !== undefined) return short(value.net);
    return JSON.stringify([value.device,value.value,value.footprint]);
  }
  function transition(change) {
    if (previous) return short(change.before)+" → "+short(change.after);
    const from = row.kind==="part_added" ? "无此器件" : short(change.before);
    const to = row.kind==="part_removed" ? "无此器件" : short(change.after);
    return from+" → "+to;
  }
  const words = [row.type];
  if (row.ref) words.unshift(endpoint(row.ref,row.pin));
  else if (row.pin) words.unshift(endpoint(row.before?.ref || row.after?.ref || row.board?.ref || "",row.pin));
  if (row.observed) {
    words.push("计划 "+transition(row.expected),
      "实测 "+short(row.observed.before)+" → "+short(row.observed.after));
  } else if ("before" in row || "after" in row) {
    words.push(transition(row));
    if (!previous && row.unmatched_pins) words.push(row.unmatched_pins+" 个单侧引脚");
    if (row.placement) words.push(row.placement.summary);
    if (row.sync_hint) {
      const h = row.sync_hint;
      words.push(h.label);
      if (h.lost || h.gained) words.push("同网减少 "+h.lost+"，新增 "+h.gained);
    }
    if (row.kind === "watch") words.push("移除 "+JSON.stringify(row.removed)+"，新增 "+JSON.stringify(row.added));
  } else if ("board" in row) words.push(short(row.board));
  else if ("net" in row) words.push(row.missing_part ? "无此器件" : short(row.net));
  else if (row.scope) words.push(summary.mode);
  const sync = !previous && summary.sync;
  const sources = [
    [sync ? "原理图" : "前",row.before_source || row.before?.source],
    [sync ? "PCB" : "后",row.after_source || row.after?.source],
    ["板",row.source || row.board?.source],["清单",row.plan_source]
  ];
  for (const [side,src] of sources) {
    if (!src || (side === "板" && JSON.stringify(src) === JSON.stringify(row.plan_source))) continue;
    words.push(side+" "+src.file+"#"+src.lines.join(","));
  }
  words.push(reviewMarker(summary,row));
  return words.join(" · ");
}
function reviewPacket(result,rows) {
  const summary = briefSummary(result);
  const evidence = Array.from(rows,({fact,note},n)=>({
    id:"E"+String(n+1).padStart(2,"0"), ...fact, question:note || undefined
  }));
  const reply_template = evidence.map(row=>[row.id,citation(summary,row),"",""]);
  return {summary,evidence,reply_template};
}

function checkReply(packet,raw) {
  const expected = new Map(packet.reply_template.map(([id,quote])=>[id,quote]));
  const invalid = message=>({ok:false,errors:[message],items:[]});
  if (!expected.size) return invalid("请先选取证据。");
  if (raw.length > maxReplyLength) return invalid("回复超过 1,048,576 个字符，请分批复核。");
  let data;
  try {
    const text = raw.trim();
    const block = /^```(?:json)?[ \t]*\r?\n([\s\S]*?)\r?\n```$/i.exec(text);
    data = JSON.parse(block ? block[1] : text);
  } catch {
    return invalid("未读到完整 JSON。请粘贴整个回复数组，去掉数组外的说明文字。");
  }
  if (!Array.isArray(data)) return invalid("请按模板提交数组，每条记录为四个字符串。");
  if (data.length > expected.size+100) return invalid("回复条数远多于所选证据，请核实复核单版本。");
  const seen = new Set(), errors = [], items = [];
  for (const [n,row] of data.entries()) {
    if (!Array.isArray(row) || row.length!==4 || !row.every(s=>typeof s==="string")) {
      errors.push("第 "+(n+1)+" 条格式有误。每条应为编号、原文引用、待办类型和下一步。");
      continue;
    }
    const [id,quote,task,step] = row;
    if (!expected.has(id)) {
      errors.push("第 "+(n+1)+" 条引用了当前复核单以外的编号。");
      continue;
    }
    if (seen.has(id)) {
      errors.push(id+" 重复回复。");
      continue;
    }
    seen.add(id);
    if (quote !== expected.get(id)) {
      errors.push(id+" 引用不符。请确认变化方向、行号、问题或复核单版本。当前引用为 "+expected.get(id));
    }
    if (!reviewTasks.includes(task)) errors.push(id+" 请选择待办类型 "+reviewTasks.join("、")+"。");
    if (!step.trim() || step.length>500 || /[\x00-\x1f\x7f\u2028-\u202e\u2066-\u2069\ud800-\udfff]/u.test(step)) {
      errors.push(id+" 请给出 1 至 500 字符的单行核查步骤。");
    }
    items.push({id,quote,task,step});
  }
  for (const id of expected.keys()) if (!seen.has(id)) errors.push(id+" 缺少回复。");
  return {ok:!errors.length,errors,items:errors.length ? [] : items};
}
