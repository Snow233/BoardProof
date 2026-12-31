"use strict";
// A direct jump to a late finding should never create thousands of buttons.
const reviewPageSize = 100;
function inReviewGroup(item,group,pair) {
  if (group === "priority") return !!item.sync_hint && item.sync_hint.reason !== "same_members";
  if (group === "same_members") {
    return item.sync_hint?.reason === "same_members" &&
      (!pair || (item.before === pair.before && item.after === pair.after));
  }
  return group === "all" || item.severity === group || item.approval === group;
}
function reviewPage(count, at) {
  const position = Math.min(count-1,Math.max(0,at));
  const start = count ? Math.floor(position/reviewPageSize)*reviewPageSize : 0;
  const end = Math.min(start+reviewPageSize,count);
  return {start,end,previous:start ? start-reviewPageSize : null,next:end<count ? end : null};
}
function chooseSide(item, single, previous) {
  if (single) return "board";
  if (item?.planned) return "after";
  if (item?.kind === "part_removed" || item?.kind === "pin_removed" ||
      (item?.kind === "watch" && item.after === null) || (item?.placement && !item.after_ref)) return "before";
  if (item?.kind === "part_added" || item?.kind === "pin_added") return "after";
  return previous === "before" ? "before" : "after";
}
function fitEvidence(top,bottom,height) {
  if (bottom-top > height-20) return null;
  if (bottom > height-10) return bottom-height+10;
  if (top < 10) return top-10;
  return 0;
}
function drawPageLinks(page) {
  const bar = byId("rowPages");
  bar.hidden = visible.length <= reviewPageSize;
  bar.replaceChildren();
  if (bar.hidden) return;
  const go = at => {
    if (at === null) return;
    jump(visible[at],side);
    byId("rows").querySelector('[aria-pressed=true]')?.focus({preventScroll:true});
  };
  const prev = control("上一组",()=>go(page.previous)), next = control("下一组",()=>go(page.next));
  prev.disabled = page.previous===null;
  next.disabled = page.next===null;
  bar.append(prev,$("span",(page.start+1)+"–"+page.end+" / "+visible.length,"mono"),next);
}
function revealEvidence(keepSwitch=false) {
  // When the viewport is short, reveal both the map switch and the evidence
  // if they fit. Never auto-scroll on the initial render or while typing.
  const detail = byId("detail");
  const top = byId("mapTitle").closest(".visual").getBoundingClientRect().top;
  const bottom = detail.getBoundingClientRect().bottom;
  const height = window.innerHeight;
  const delta = fitEvidence(top,bottom,height);
  if (delta !== null) {
    if (delta) window.scrollBy(0,delta);
  } else if (!keepSwitch) {
    const area = detail.getBoundingClientRect();
    if (area.top < 0 || area.bottom > height) {
      detail.scrollIntoView({block:area.height > height-20 ? "start" : "nearest"});
    }
  }
}
function setFolded(folded) {
  byId("map").hidden = folded;
  byId("foldMap").setAttribute("aria-expanded",String(!folded));
  byId("foldMap").textContent = folded ? "展开板图" : "收起板图";
}
function markSide() {
  for (const panel of byId("detail").querySelectorAll("[data-side]")) {
    panel.setAttribute("aria-current",String(panel.dataset.side === side));
  }
}
function reviewTurns(detail) {
  if (probe || !selected || visible.length < 2) return;
  const at = visible.indexOf(selected);
  if (at === -1) return; // Watch-only rows do not belong to the filtered list.
  const heading = detail.querySelector("h2")?.parentElement;
  if (!heading) return;
  const nav = $("div",null,"turns");
  const move = direction=>{
    if (!visible[at+direction]) return;
    jump(visible[at+direction],side);
    const buttons = detail.querySelectorAll(".turns button");
    const next = buttons[direction===1 ? 1 : 0];
    (next?.disabled ? buttons[direction===1 ? 0 : 1] : next)?.focus({preventScroll:true});
  };
  const prev = control("上一项",()=>move(-1)), next = control("下一项",()=>move(1));
  prev.disabled = at===0;
  next.disabled = at===visible.length-1;
  const progress = $("span",(at+1)+" / "+visible.length,"mono");
  progress.title = "当前筛选中的位置";
  nav.append(prev,progress,next);
  heading.append(nav);
}
