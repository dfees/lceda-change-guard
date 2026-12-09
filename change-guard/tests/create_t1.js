/* Fixture construction only: rename the known R1 resistor on the isolated public-derived .eprj2. */
const {projectUuid, page, schematicUuid, pcb: pcbUuid, destination} = __CLI__.args;
function require(condition, message) { if (!condition) throw new Error(message); }
require(/\/fixture\/\.change-guard-t1\/t1-[0-9a-f]{12}$/.test(destination), "Expected dedicated T1 fixture destination");
async function activate(uuid, getter) {
    const tab = await eda.dmt_EditorControl.openDocument(uuid);
    require(tab && await eda.dmt_EditorControl.waitForDocumentReady(tab, 20000), "Document unavailable");
    await eda.dmt_EditorControl.activateDocument(tab);
    require((await getter())?.uuid === uuid
        && (await eda.dmt_Project.getCurrentProjectInfo())?.uuid === projectUuid, "Invalid T1 fixture context");
}
async function rename(api, save) {
    const parts = await api.getAll();
    const matches = parts.filter(item => item.getState_Designator() === "R1");
    require(matches.length === 1 && !parts.some(item => item.getState_Designator() === "R7"), "Fixture did not have a unique R1 and unused R7");
    const id = matches[0].getState_PrimitiveId();
    require(matches[0].getState_OtherProperty()?.Value === "10k", "Existing R1 must be 10k");
    await api.modify(id, {designator: "R7"});
    const actual = await api.get(id);
    require(actual?.getState_Designator() === "R7" && actual?.getState_OtherProperty()?.Value === "10k", "Rename did not retain the 10k resistor");
    require(await save() === true, "Native save failed");
}
await activate(page, () => eda.dmt_Schematic.getCurrentSchematicPageInfo());
await rename(eda.sch_PrimitiveComponent, () => eda.sch_Document.save());
require((await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:20000}))?.ok, "Schematic did not finish saving");
await activate(pcbUuid, () => eda.dmt_Pcb.getCurrentPcbInfo());
await rename(eda.pcb_PrimitiveComponent, () => eda.pcb_Document.save());
require(await eda.pcb_Document.importChanges(schematicUuid, true) === true, "Could not synchronize the fixture");
require(await eda.pcb_Document.save() === true, "Could not save synchronized fixture");
const archive = await eda.sys_FileManager.getProjectFile("change-guard-t1", undefined, "epro2");
require(archive && archive.name.endsWith(".epro2") && archive.size > 0 && archive.size < 8 * 1024 * 1024, "Missing bounded native archive");
const converted = await eda.sys_FileManager.importProjectByProjectFile(archive, "JLCEDA Pro", undefined,
    {operation:"Offline Client Local Path", folderPath:destination, fileFormat:"eprj3"});
return {renamed: {before:"R1", after:"R7", value:"10k"}, archive: {name:archive.name, size:archive.size}, imported:converted ?? null};
