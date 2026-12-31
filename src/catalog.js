"use strict";
// Pure data helpers shared by the offline viewer and its optional Node tests.
// Labels are never parsed back into identities, including when refs contain dots.
const collator = new Intl.Collator("en",{numeric:true});
const sourcingTitles = new Map([
  ["manufacturer","制造商"], ["manufacturer_part","厂家料号"], ["supplier","供应商"],
  ["supplier_part","供应商料号"], ["add_into_bom","BOM 收录标记"]
]);
function materialDescription(part) {
  const fields = [part.device,part.value,part.footprint].filter(Boolean);
  for (const [key,title] of sourcingTitles) if (part[key]) fields.push(title+" "+part[key]);
  return fields.join(" · ");
}
const endpoint = (ref, pin) => !pin ? ref : /[."\[\]\\]/.test(ref + pin)
  ? JSON.stringify([ref,pin]) : ref + "." + pin;

function catalogFor(board) {
  const parts = new Map(), nets = new Map(), records = [];
  const add = (kind, name, ref, pin, net, hint, key=name) => {
    records.push({kind, name, ref, pin, net, hint, search:key.toLowerCase()});
  };
  for (const p of board.parts) {
    parts.set(p.ref,p);
    const description = materialDescription(p);
    add("part",p.ref,p.ref,"","",description,[p.ref,description,p.uid].join(" "));
    for (const pin of Object.keys(p.pins).sort(collator.compare)) {
      const net = p.pins[pin], name = endpoint(p.ref,pin);
      add("pin",name,p.ref,pin,net,net || "空网",name + " " + p.ref + "." + pin);
      if (net) {
        if (!nets.has(net)) nets.set(net,[]);
        nets.get(net).push({ref:p.ref,pin,net});
      }
    }
  }
  for (const [net, members] of nets) add("net",net,"","",net,members.length + " 个引脚");
  return {parts,nets,records,trace:board.trace};
}

function makeCatalog(c) {
  if (c.board) return {board:catalogFor(c.board)};
  const before = catalogFor(c.before), after = catalogFor(c.after);
  const forward = new Map(), reverse = new Map();
  function match(a,b) {
    forward.set(a,b);
    reverse.set(b,a);
  }
  // Keep this in lockstep with review._align, including designator re-use.
  if (!c.result.sync) {
    const ids = new Map();
    for (const p of after.parts.values()) if (p.uid) ids.set(p.uid,p.ref);
    for (const p of before.parts.values()) if (ids.has(p.uid)) match(p.ref,ids.get(p.uid));
  }
  for (const ref of before.parts.keys()) {
    if (!forward.has(ref) && !reverse.has(ref) && after.parts.has(ref)) match(ref,ref);
  }
  return {before,after,forward,reverse};
}

// Only for --sync, where identities are exact (designator, pin) pairs.
// Resolve full changed-peer lists on demand, never from display labels or
// truncated previews. Two unassigned pins do not form a shared network.
function syncPeerChanges(index, issue, version, peers) {
  const other = version === "before" ? "after" : "before";
  const net = issue[other];
  if (!net) return peers;
  return peers.filter(({ref,pin})=>{
    const pins = index[other].parts.get(ref)?.pins;
    return !pins || !Object.hasOwn(pins,pin) || pins[pin]!==net;
  });
}

function findRecords(index, query, scope="all") {
  const word = query.trim().toLowerCase();
  const exact = [], prefixes = [], others = [];
  for (const row of index.records) {
    if (scope !== "all" && scope !== row.kind) continue;
    if (word && !row.search.includes(word)) continue;
    const name = row.name.toLowerCase();
    (name === word ? exact : name.startsWith(word) ? prefixes : others).push(row);
  }
  return exact.concat(prefixes, others);
}

function probeFor(index, version, {ref="",pin="",net=""}) {
  const probe = {origin:version, ref, pin, netName:ref ? "" : net, kind:"probe"};
  const versions = index.board ? ["board"] : ["before","after"];
  for (const s of versions) {
    const target = version === s ? ref : (version === "before" ? index.forward : index.reverse).get(ref);
    const part = index[s].parts.get(target);
    probe[s+"_ref"] = part?.ref || "";
    probe[s] = !ref ? (index[s].nets.has(net) ? net : null)
      : part && pin && Object.hasOwn(part.pins,pin) ? part.pins[pin] : null;
  }
  return probe;
}

function pinLines(index, ref, pin) {
  const trace = index.trace;
  if (!trace || !Object.hasOwn(trace.lines,ref) || !Object.hasOwn(trace.lines[ref],pin)) return null;
  return {file:trace.file, lines:trace.lines[ref][pin]};
}
