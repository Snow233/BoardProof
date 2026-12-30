// Read-only body for JLCEDA Pro CLI invoke. Select one schematic, never a simulation.
const requested = __CLI__.args?.schematic;
let available = [];
for (let attempt = 0; attempt < 25; attempt++) {
  available = (await eda.dmt_Schematic.getAllSchematicsInfo() || [])
    .filter(doc => doc.itemType === "Schematic" && doc.page?.length);
  if (available.length) break;
  await new Promise(resolve => setTimeout(resolve, 400));
}
const docs = available.filter(doc => !requested || doc.name === requested || doc.uuid === requested);
if (docs.length !== 1) {
  throw Error("请指定唯一原理图，可选 " + (available.map(doc => doc.name).join("、") || "无"));
}
if (__CLI__.args?.expectedUuid && docs[0].uuid !== __CLI__.args.expectedUuid) {
  throw Error("原理图与工程索引不符");
}
if (__CLI__.args?.expectedPages) {
  const actual = docs[0].page.map(p=>p.uuid).sort();
  if (JSON.stringify(actual) !== JSON.stringify([...__CLI__.args.expectedPages].sort())) {
    throw Error("原理图页列表与工程索引不符");
  }
}
const editor = eda.dmt_EditorControl;
const tab = await editor.openDocument(docs[0].page[0].uuid);
if (!tab || !(await editor.activateDocument(tab)) || !(await editor.waitForDocumentReady(tab, 30000))) {
  throw Error("原理图未就绪");
}
const file = await eda.sch_ManufactureData.getNetlistFile("BoardProof", "JLCEDA");
if (!file?.size) throw Error("未能导出原理图网表");
return await file.text();
