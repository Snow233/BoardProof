// Code body for JLCEDA Pro "invoke --code-file". Only reads the chosen board.
const requested = __CLI__.args?.pcb;
// A new CLI session can exist briefly before its project tree is populated.
let boards;
for (let attempt = 0; attempt < 25; attempt++) {
  boards = await eda.dmt_Pcb.getAllPcbsInfo();
  if (boards?.length) break;
  await new Promise(resolve => setTimeout(resolve, 400));
}
if (!boards?.length) throw Error("未读到 PCB，请确认工程已加载");
const pcbs = boards
  .filter(b => !requested || b.name === requested || b.uuid === requested);
if (pcbs.length !== 1) throw Error("需要指定唯一的 PCB 名称或 UUID");
if (__CLI__.args?.expectedUuid && pcbs[0].uuid !== __CLI__.args.expectedUuid) {
  throw Error("PCB 与工程索引不符");
}
const editor = eda.dmt_EditorControl;
const tab = await editor.openDocument(pcbs[0].uuid);
if (!tab || !(await editor.activateDocument(tab)) || !(await editor.waitForDocumentReady(tab, 30000))) {
  throw Error("PCB 文档未就绪");
}
const components = await eda.pcb_PrimitiveComponent.getAll();
if (!components?.length) throw Error("编辑器未返回器件");
if (__CLI__.args?.placementOnly === true) {
  const rows = components.map(part => [
    part.getState_Designator(), part.getState_X(), part.getState_Y(),
    part.getState_Layer(), part.getState_Rotation(),
  ]);
  return {pcb: pcbs[0].name, rows};
}
const parts = [];
for (const part of components) {
  const pads = await part.getAllPins();
  parts.push({
    ref: part.getState_Designator(),
    pads: pads.map(pad => [pad.getState_PadNumber(), pad.getState_Net()]),
  });
}
return {pcb: pcbs[0].name, parts};
