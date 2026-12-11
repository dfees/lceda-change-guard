const {projectUuid, page, schematicUuid, pcb: pcbUuid} = __CLI__.args;
const editor = eda.dmt_EditorControl;
const values = [["R7", "10k"], ["R2", "22k"]];
function require(condition, message) {
    if (!condition) throw new Error(message);
}
async function activate(uuid, current) {
    const tab = await editor.openDocument(uuid);
    require(tab && await editor.waitForDocumentReady(tab, 20000), "Document unavailable");
    await editor.activateDocument(tab);
    require((await current())?.uuid === uuid
        && (await eda.dmt_Project.getCurrentProjectInfo())?.uuid === projectUuid, "Fixture document scope changed");
}
const sch = eda.sch_PrimitiveComponent;
const pcb = eda.pcb_PrimitiveComponent;
await activate(page, () => eda.dmt_Schematic.getCurrentSchematicPageInfo());
const schParts = (await sch.getAll()).filter(part => part.getState_ComponentType() === "part");
require(schParts.length === values.length, "Unrecognized round-8 schematic");
for (const [ref, value] of values) {
    const found = schParts.filter(part => part.getState_Designator() === ref);
    require(found.length === 1, "Unexpected circuit designator");
    const part = found[0];
    const primitive = part.getState_PrimitiveId();
    await sch.modify(primitive, {otherProperty: {...part.getState_OtherProperty(), Value: value}});
    require((await sch.get(primitive))?.getState_OtherProperty()?.Value === value, "Fixture schematic value unavailable");
}
require(await eda.sch_Document.save() === true
    && (await eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 20000}))?.ok, "Fixture schematic did not persist");

await activate(pcbUuid, () => eda.dmt_Pcb.getCurrentPcbInfo());
const pcbParts = await pcb.getAll();
require(pcbParts.length === values.length, "Unrecognized round-8 PCB");
for (const [ref] of values) {
    const found = pcbParts.filter(part => part.getState_UniqueId() === ref.toLowerCase());
    require(found.length === 1, "Fixture PCB association unavailable");
    if (found[0].getState_Designator() !== ref) {
        await pcb.modify(found[0].getState_PrimitiveId(), {designator: ref});
    }
}
require(await eda.pcb_Document.save() === true, "Fixture PCB binding did not persist");
require(await eda.pcb_Document.importChanges(schematicUuid, true) === true, "Fixture PCB synchronization failed");
require(await eda.pcb_Document.save() === true, "Fixture PCB write did not persist");
const actual = (await pcb.getAll()).map(part => [part.getState_Designator(), part.getState_OtherProperty()?.Value]);
require(values.every(([ref, value]) => actual.some(row => row[0] === ref && row[1] === value)), "Fixture PCB baseline values unavailable");
return {applied: true, values: actual};
