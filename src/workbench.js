"use strict";
const el = id=>document.getElementById(id);
const modes = {
  compare:{
    heading:"打样前，核对 PCB 改了什么",
    intro:"对照两版设计和变更单，找出漏改的引脚、计划外换型和指定接口的移位。",
    sample:"试用换型示例", prompt:"选择改版前后的文件", left:"改版前", right:"改版后",
    hint:"按器件 ID 对齐，区分重编号、改接、换脚和物料变化。",
    note:"有变更单时，在核对选项中选择独立的 CSV 或 JSON 清单。严格检查会标出所有待核项，即使它们都已列入清单。",
    plan:"改版审批表（选填）", strict:"有待核变化时返回 1"
  },
  sync:{
    heading:"原理图改完，PCB 跟上了吗？",
    intro:"先查缺件、空网和接线差异，再按组核对引脚完全相同的网络名称。",
    sample:"试用图板差异示例", prompt:"原理图网表与 PCB 一一核对", left:"原理图网表", right:"PCB",
    hint:"按位号和引脚编号核对网名。缺件、缺脚和空网分别展示。",
    note:"左侧选择原理图导出的 JLCEDA 网表，右侧选择对应的 PCB。此检查不写回工程，也不核验物料或布线。发现差异时返回 1。"
  },
  lint:{
    heading:"这些引脚应该留空吗？",
    intro:"对照一块板和预留脚清单，找出误接电源的备用脚和已经失效的留空记录。",
    sample:"试用预留脚示例", prompt:"检查单板上的空网和预留脚", left:"待检查的板",
    hint:"检查空网、单端网络、局部网络以及多个引脚共用的 NC 网络。",
    note:"独立的预留脚清单应写明位号、脚号、器件 UID 和留空理由。换件、缺脚或接入电源时，原确认记录可能失效。",
    plan:"预留脚清单（选填）",strict:"发现错误或警告时返回 1"
  }
};
const sampleData = JSON.parse(el("samples").textContent);
const extensions = ".zip,.epcb2,.net,.json";
const limit = 128*1024*1024;
let mode = "compare", files = {}, urls = [], busy = false;
// Keep File references only for this tab. Switching modes must not mix a
// comparison plan with the NC list or silently reset the engineer's checks.
const drafts = new Map();
const toggles = ["impact","bom","strict"];
// Read at most one ZIP index at a time, using the same loopback server as
// review. Weak keys keep file choices scoped to the lifetime of this page.
const indexes = new WeakMap();
let requests = Promise.resolve();
function request(path, body) {
  const result = requests.then(async()=>{
    try {
      const response = await fetch(path,{method:"POST",body,
        headers:{"Content-Type":"application/octet-stream","X-BoardProof-Key":localKey}});
      return {ok:response.ok,data:await response.json()};
    } catch {
      return {ok:false,data:{error:"无法连接本机工作台。请确认终端仍在运行，并使用本次启动的地址。"}};
    }
  });
  requests = result.then(()=>{});
  return result;
}
function inspectZip(file) {
  if (!indexes.has(file)) indexes.set(file,request("/boards",file).then(({ok,data})=>{
    if (!ok) indexes.delete(file);
    return data;
  }));
  return indexes.get(file);
}
const formatSize = size=>size >= 1048576 ? (size/1048576).toFixed(1)+" MiB"
  : size < 1024 ? size+" B" : (size/1024).toFixed(1)+" KiB";
function error(message) {
  el("error").textContent = message;
  el("error").hidden = !message;
  if (message) el("error").scrollIntoView({block:"nearest"});
}
function summary() {
  const values = Object.values(files), size = values.reduce((n,f)=>n+f.size,0);
  el("summary").textContent = values.length ? "已选 "+values.length+" 份文件 · "+formatSize(size)
    : "可点击或拖放选择文件 · 合计不超过 128 MiB";
}
function element(tag,cls,text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text) node.textContent = text;
  return node;
}
function slot(role, title, accept, previousBoard="") {
  const fixed = role === "plan";
  const section = element("div","slot"), tag = element("div","tag"), drop = element("label","drop");
  const remove = element("button","remove","移除");
  if (!fixed) tag.append(element("i","",role === "left" ? "01" : "02"));
  tag.append(element("span","",title),remove);
  const input = element("input");
  input.type = "file";
  input.accept = accept;
  input.setAttribute("aria-label","选择"+title);
  const name = element("b"), detail = element("small");
  if (!fixed) {
    // Static icon. File data is only ever assigned to textContent.
    const icon = document.createElementNS("http://www.w3.org/2000/svg","svg");
    icon.setAttribute("viewBox","0 0 32 32");
    icon.setAttribute("aria-hidden","true");
    const path = document.createElementNS(icon.namespaceURI,"path");
    path.setAttribute("d","M8 3h11l6 6v20H7V3zM19 3v7h6M11 18l5-5 5 5M16 13v11");
    icon.append(path);
    drop.append(icon);
  }
  drop.append(name,detail,input);
  section.append(tag,drop);
  const board = element("label","field","工程中的 PCB");
  const choice = element("select"), description = element("small");
  choice.id = role+"Board";
  choice.setAttribute("aria-label",title+"选板");
  description.setAttribute("role","status");
  board.append(choice, description);
  board.style.marginTop = "9px";
  if (!fixed) section.append(board);
  async function list(file, preferred) {
    choice.add(new Option("读取工程索引…",""));
    description.textContent = "只在本机列出板名和 UUID";
    const data = await inspectZip(file);
    if (files[role] !== file || !section.isConnected) return;
    choice.replaceChildren();
    if (data.error) {
      choice.add(new Option("无法读取，请重新选择 ZIP",""));
      description.className = "bad";
      description.textContent = data.error;
      return;
    }
    const boards = data.boards;
    if (boards.length > 1) choice.add(new Option("请选择一块 PCB（共 "+boards.length+" 块）",""));
    for (const row of boards) {
      const option = new Option(row.title + " · " + row.uuid, row.selector || "");
      if (!row.selector) {
        option.disabled = true;
        option.textContent += "（选择标识冲突）";
      }
      choice.add(option);
    }
    choice.disabled = false;
    if (preferred && boards.some(row=>row.selector===preferred)) choice.value = preferred;
    choice.onchange = ()=>{
      const row = boards.find(b=>b.selector===choice.value);
      description.textContent = row ? "已选 " + row.title + " · UUID " + row.uuid
        : "多板工程需明确选板，核对时会重新校验文件。";
      error("");
    };
    choice.onchange();
  }
  function select(file, preferred="") {
    error("");
    input.value = "";
    delete files[role];
    const ext = file?.name.slice(file.name.lastIndexOf(".")).toLowerCase();
    if (file && !accept.split(",").includes(ext)) {
      error(title+"不支持此文件。"+(ext === ".eprj3" ? "请将 .eprj3 和 pcb 目录一起压缩为 ZIP。" : "可选 "+accept));
    } else if (file && !file.size) error(title+"文件为空，请重新选择。");
    else if (file?.size > limit) error(title+"文件超过 128 MiB，请用命令行处理。");
    else if (file) files[role] = file;
    const selected = files[role];
    name.textContent = selected?.name || (fixed ? "选择清单" : "点击或拖入文件");
    detail.textContent = selected ? formatSize(selected.size)+" · 点击替换" : accept.split(",").join("   ");
    drop.classList.toggle("ready",!!selected);
    remove.hidden = !selected;
    remove.setAttribute("aria-label","移除"+title);
    choice.replaceChildren();
    choice.disabled = true;
    choice.onchange = null;
    description.className = "";
    board.hidden = !selected || ext !== ".zip";
    choice.required = !board.hidden;
    if (!board.hidden) list(selected,preferred);
    summary();
  }
  input.onchange = ()=>{if (input.files.length) select(input.files[0]);};
  drop.ondragover = event=>{event.preventDefault(); drop.classList.add("over");};
  drop.ondragleave = ()=>drop.classList.remove("over");
  drop.ondrop = event=>{
    event.preventDefault();
    drop.classList.remove("over");
    if (event.dataTransfer.files.length !== 1) return error("请每次只选择一份文件。");
    select(event.dataTransfer.files[0]);
  };
  remove.onclick = ()=>select(null);
  select(files[role],previousBoard);
  return section;
}
function switchMode(value) {
  if (value === mode || busy) return;
  drafts.set(mode, {
    files, watch:el("watch").value, placement:el("placement").value,
    left:el("leftBoard").value, right:el("rightBoard")?.value,
    checks:Object.fromEntries(toggles.map(key=>[key, el(key).checked]))
  });
  const previous = drafts.get(value);
  drafts.delete(value);
  setup(value, false, previous);
}
function setup(value, sample=false, previous={}) {
  mode = value;
  files = previous.files || {};
  if (sample) {
    for (const [role,[name,data]] of Object.entries(sampleData[sample])) {
      files[role] = new File([Uint8Array.from(atob(data),c=>c.charCodeAt(0))],name);
    }
  }
  const m = modes[value];
  for (const tab of document.querySelectorAll("[data-mode]")) tab.setAttribute("aria-pressed",String(tab.dataset.mode===mode));
  for (const id of ["heading","intro","prompt","hint","note","sample"]) el(id).textContent = m[id];
  el("cards").replaceChildren(slot("left",m.left,mode==="sync"?".net,.json":extensions,previous.left));
  if (m.right) el("cards").append(slot("right",m.right,extensions,previous.right));
  el("plan").hidden = !m.plan;
  el("plan").replaceChildren();
  if (m.plan) el("plan").append(slot("plan",m.plan,mode==="lint"?".csv":".csv,.json"));
  el("watchLabel").hidden = el("impactLabel").hidden = mode==="lint";
  el("placementLabel").hidden = el("shift").hidden = el("order").hidden = mode!=="compare";
  el("rename").hidden = mode!=="sync";
  el("bomLabel").hidden = mode!=="compare";
  el("strictLabel").hidden = mode==="sync";
  el("strictText").textContent = m.strict || "";
  el("watch").value = previous.watch || "";
  el("placement").value = previous.placement || "";
  for (const key of toggles) el(key).checked = previous.checks?.[key] ?? true;
  error("");
  summary();
}
let previewTimer, exportPort, hasNotes = false;
function connectExports(frame) {
  if (exportPort) exportPort.close();
  const channel = new MessageChannel();
  exportPort = channel.port1;
  el("importReview").hidden = hasNotes;
  exportPort.onmessage = event=>{
    if (exportPort !== channel.port1 || el("out").hidden) return;
    const file = event.data;
    if (!file || typeof file.text !== "string" || !hasNotes) return;
    const kinds = new Map([["review","BoardProof-Review.md"],["feedback","BoardProof-Feedback.md"]]);
    if (!kinds.has(file.kind)) return;
    const link = document.createElement("a");
    link.download = kinds.get(file.kind);
    link.href = URL.createObjectURL(new Blob([file.text],{type:"text/markdown;charset=utf-8"}));
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(()=>URL.revokeObjectURL(link.href),30000);
  };
  // Only a port is transferred, to this specific opaque frame. The workbench
  // owns both fixed filenames and URLs. Neither text nor URLs go to Python.
  frame.contentWindow.postMessage("boardproof-export-port","*",[channel.port2]);
}
el("importFile").onchange = ()=>{
  const file = el("importFile").files[0];
  el("importFile").value = "";
  if (!file || !exportPort || hasNotes || el("out").hidden) return;
  if (!/\.md$/i.test(file.name) || file.size>4*1024*1024) {
    el("previewInfo").hidden = false;
    el("previewInfo").textContent = "请选择本工具保存的 Markdown 复核文件，大小不超过 4 MiB。";
    return;
  }
  el("previewInfo").hidden = true;
  exportPort.postMessage({kind:"restore",file});
};
window.addEventListener("message", event=>{
  const frame = el("frame");
  // srcdoc runs in a sandbox with a distinct opaque origin. Listen only to
  // the known frame's fixed status signals. No content is accepted here.
  if (event.source !== frame.contentWindow || event.origin !== "null" || !frame.hasAttribute("srcdoc")) return;
  if (event.data === "boardproof-has-notes" || event.data === "boardproof-no-notes") {
    hasNotes = event.data === "boardproof-has-notes";
    el("importReview").hidden = hasNotes || !exportPort;
    if (!hasNotes) el("leaveNotice").hidden = true;
    return;
  }
  if (event.data !== "boardproof-preview-ready") return;
  clearTimeout(previewTimer);
  el("previewInfo").hidden = true;
  connectExports(frame);
});
function expandReport(expanded) {
  el("out").classList.toggle("expanded",expanded);
  el("expand").textContent = expanded ? "恢复预览" : "放大预览";
  el("expand").setAttribute("aria-pressed",String(expanded));
  document.querySelector("header").hidden = expanded;
}
el("expand").onclick = ()=>expandReport(!el("out").classList.contains("expanded"));
function clearResult() {
  clearTimeout(previewTimer);
  if (exportPort) exportPort.close();
  exportPort = null;
  el("importReview").hidden = true;
  hasNotes = false;
  el("leaveNotice").hidden = true;
  expandReport(false);
  el("out").hidden = true;
  el("frame").removeAttribute("srcdoc");
  for (const url of urls) URL.revokeObjectURL(url);
  urls = [];
  for (const key of ["html","json","markdown","sarif"]) el(key).removeAttribute("href");
}
function show(data) {
  const types = {html:"text/html",json:"application/json",markdown:"text/markdown",sarif:"application/sarif+json"};
  for (const [key,type] of Object.entries(types)) {
    const url = URL.createObjectURL(new Blob([data[key]],{type:type+";charset=utf-8"}));
    el(key).href = url;
    urls.push(url);
  }
  el("setup").hidden = el("help").hidden = true;
  el("out").hidden = false;
  const info = el("previewInfo");
  info.textContent = "正在准备交互预览…";
  info.hidden = false;
  // The downloaded HTML stays self-contained. Some embedded browsers block
  // navigating sandboxed subframes to blob: even though downloads succeed.
  el("frame").srcdoc = data.html;
  previewTimer = setTimeout(()=>{
    info.textContent = "尚未显示预览。可点上方 HTML 保存报告，双击下载的文件继续复核。";
  },6000);
  el("status").className = data.attention ? "warn" : "";
  el("status").textContent = "退出 " + data.status + " · " + data.summary;
  window.scrollTo(0,0);
  el("back").focus({preventScroll:true});
}
async function run() {
  if (busy) return;
  clearResult();
  error("");
  if (!files.left || (mode!=="lint" && !files.right)) return error("请选择"+modes[mode][files.left?"right":"left"]+"文件。");
  for (const role of ["left","right"]) {
    const board = el(role+"Board");
    if (board?.required && !board.value) {
      error(modes[mode][role]+"尚未选板。"+(board.disabled ? "请检查索引的读取提示。" : "请从列表中选择一块 PCB。"));
      board.focus({preventScroll:true});
      return;
    }
  }
  const parts = Object.entries(files);
  if (parts.reduce((n,[,f])=>n+f.size,0)>limit) return error("所选文件合计超过 128 MiB，请用命令行处理。");
  const targets = mode==="compare" && el("placement").value.trim();
  const placement = targets ? targets.split(/[,，]/).map(v=>v.trim()) : [];
  if (placement.includes("") || new Set(placement).size!==placement.length) {
    error("关键件位号为空或重复。请用逗号分隔旧版位号，例如 J1, J2。");
    el("placement").focus({preventScroll:true});
    return;
  }
  const metadata = {
    placement,
    mode, files:parts.map(([role,f])=>({role,name:f.name,size:f.size})),
    before_pcb:el("leftBoard").value.trim(), after_pcb:el("rightBoard")?.value.trim() || "",
    watch:el("watch").value.trim(), impact:mode!=="lint" && el("impact").checked,
    bom:mode==="compare" && el("bom").checked, strict:mode!=="sync" && el("strict").checked
  };
  const payload = new Blob([JSON.stringify(metadata)+"\n",...parts.map(([,file])=>file)]);
  busy = true;
  el("run").textContent = "正在核对…";
  el("setup").inert = true;
  try {
    const {ok,data} = await request("/review",payload);
    if (ok) show(data);
    else error((data.status===2 ? "输入错误 · 退出 2 · " : "") + (data.error || "无法核对所选文件，请重新选择。"));
  } catch {
    error("未能显示本次报告，请重新核对或改用命令行。");
  } finally {
    el("setup").inert = false;
    el("run").textContent = "生成审查报告 →";
    busy = false;
  }
}
el("run").onclick = run;
el("reset").onclick = ()=>setup(mode);
el("sample").onclick = ()=>setup(mode,mode);
el("shift").onclick = ()=>setup("compare","shift",{placement:"J1, J2",watch:"J1"});
el("order").onclick = ()=>setup("compare","order");
el("rename").onclick = ()=>setup("sync","rename");
function adjustInputs() {
  clearResult();
  el("setup").hidden = el("help").hidden = false;
  window.scrollTo(0,0);
  el("run").focus({preventScroll:true});
}
el("back").onclick = ()=>{
  if (!hasNotes) return adjustInputs();
  el("leaveNotice").hidden = false;
  el("stay").focus();
};
el("stay").onclick = ()=>{
  el("leaveNotice").hidden = true;
  el("back").focus({preventScroll:true});
};
el("leave").onclick = adjustInputs;
for (const tab of document.querySelectorAll("[data-mode]")) tab.onclick = ()=>switchMode(tab.dataset.mode);
setup(mode);
