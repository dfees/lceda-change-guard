/* Only the locally approved single Value change, inside the checked active documents. */
const {projectUuid, page, schematicUuid, pcb: pcbUuid, projectFormat, ref, before, after} = __CLI__.args;
function require(condition, message) { if (!condition) throw new Error(message); }
require(/^[A-Za-z][A-Za-z0-9_-]*[0-9][A-Za-z0-9_-]*$/.test(ref), "Invalid component designator");
require(typeof before === "string" && typeof after === "string" && before !== after, "Invalid values");
require(projectFormat === "eprj2" || (projectFormat === "eprj3" && typeof schematicUuid === "string"
    && schematicUuid.length > 0), "Invalid bound project format or schematic scope");

async function activate(uuid, getDocument) {
    const tab = await eda.dmt_EditorControl.openDocument(uuid);
    require(tab && await eda.dmt_EditorControl.waitForDocumentReady(tab, 20000), "Document unavailable");
    await eda.dmt_EditorControl.activateDocument(tab);
    require((await getDocument())?.uuid === uuid
        && (await eda.dmt_Project.getCurrentProjectInfo())?.uuid === projectUuid, "Wrong active project or document");
}

async function part(api) {
    const parts = (await api.getAll()).filter(item => item.getState_Designator() === ref);
    require(parts.length === 1, "Missing or ambiguous target component");
    require(parts[0].getState_OtherProperty()?.Value === before, "Live component value no longer equals the approved old value");
    return parts[0].getState_PrimitiveId();
}

async function change(api, id, save) {
    const item = await api.get(id);
    const props = item?.getState_OtherProperty();
    require(item?.getState_Designator() === ref && props?.Value === before, "Component drifted before mutation");
    await api.modify(id, {otherProperty: {...props, Value: after}});
    require((await api.get(id))?.getState_OtherProperty()?.Value === after, "Read-back did not contain the new value");
    require(await save() === true, "Native save failed");
}

const sch = eda.sch_PrimitiveComponent, pcb = eda.pcb_PrimitiveComponent;
const schContext = () => eda.dmt_Schematic.getCurrentSchematicPageInfo();
const pcbContext = () => eda.dmt_Pcb.getCurrentPcbInfo();
// Verify both old values before making either mutation.
await activate(page, schContext);
const schId = await part(sch);
await activate(pcbUuid, pcbContext);
const pcbId = await part(pcb);

await activate(page, schContext);
await change(sch, schId, () => eda.sch_Document.save());
const synchronized = await eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 20000});
require(synchronized?.ok === true, "Schematic did not finish saving");
await activate(pcbUuid, pcbContext);
if (projectFormat === "eprj3") {
    require(await part(pcb) === pcbId, "PCB component drifted before synchronization");
    require(await eda.pcb_Document.importChanges(schematicUuid, true) === true, "Native PCB synchronization failed");
    await activate(pcbUuid, pcbContext);
    const synced = await pcb.get(pcbId);
    require(synced?.getState_Designator() === ref && synced.getState_OtherProperty()?.Value === after,
        "Synchronized PCB read-back did not contain the new value");
    require(await eda.pcb_Document.save() === true, "Synchronized PCB save failed");
} else {
    await change(pcb, pcbId, () => eda.pcb_Document.save());
}
const final = await pcb.get(pcbId);
require(final?.getState_Designator() === ref && final.getState_OtherProperty()?.Value === after, "Final PCB value did not match the approval");
return {applied: true, ref, before, after, schematicPrimitive: schId, pcbPrimitive: pcbId};
