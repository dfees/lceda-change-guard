/* Move a ground-return pour only in the project-owned Round 5 test variants. */
const {projectUuid, pcbUuid, mode, primitiveId} = __CLI__.args;
function need(ok, reason) { if (!ok) throw Error(reason); }
need(["create", "move"].includes(mode), "Unregistered pour scenario");
const editor = eda.dmt_EditorControl;
const tab = await editor.openDocument(pcbUuid);
need(tab && await editor.waitForDocumentReady(tab, 20000), "PCB unavailable");
await editor.activateDocument(tab);
need((await eda.dmt_Project.getCurrentProjectInfo())?.uuid === projectUuid
    && (await eda.dmt_Pcb.getCurrentPcbInfo())?.uuid === pcbUuid, "Wrong pour scenario context");
const pours = eda.pcb_PrimitivePour;
const name = "CG-RETURN-frame";
const value = await pours.getAll(undefined, 1);
const matching = value.filter(row => row.getState_Net() === "RETURN"
    && (mode === "move" ? row.getState_PrimitiveId() === primitiveId : row.getState_PourName() === name));
const frame = eda.pcb_MathPolygon.createComplexPolygon([["R", mode === "create" ? 83 : 89, 271, 57, 55, 0, 0]]);
let result;
if (mode === "create") {
    need(matching.length === 0, "Round 5 return pour already exists");
    result = await pours.create("RETURN", 1, frame, "solid", false, name, 0, 10, false);
} else {
    need(matching.length === 1, "Round 5 return-pour scope is ambiguous");
    result = await pours.modify(matching[0].getState_PrimitiveId(), {complexPolygon:frame});
}
need(result, "Round 5 return pour was not written");
const id = result.getState_PrimitiveId();
let fill;
try {
    const rebuilt = await result.rebuildCopperRegion();
    fill = {present: Boolean(rebuilt)};
} catch (error) {
    fill = {present:false, diagnostic:String(error)};
}
need(await eda.pcb_Document.save() === true, "Round 5 PCB did not save");
const polygon = result.getState_ComplexPolygon();
const source = typeof polygon?.getSourceStrictComplex === "function" ? polygon.getSourceStrictComplex()
    : typeof polygon?.getSource === "function" ? polygon.getSource() : null;
return {id, mode, fill, polygon:source};
