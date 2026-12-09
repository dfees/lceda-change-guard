/* Identify native ports and wire IDs for repeatable test edits. */
const {projectUuid, pages} = __CLI__.args;
const editor = eda.dmt_EditorControl;
const output = [];
for (const page of pages) {
    const tab = await editor.openDocument(page);
    if (!tab || !await editor.waitForDocumentReady(tab, 20000)) throw Error("Sheet unavailable");
    await editor.activateDocument(tab);
    if ((await eda.dmt_Schematic.getCurrentSchematicPageInfo())?.uuid !== page
        || (await eda.dmt_Project.getCurrentProjectInfo())?.uuid !== projectUuid) throw Error("Wrong sheet scope");
    const components = await eda.sch_PrimitiveComponent.getAll(undefined, false);
    const wires = await eda.sch_PrimitiveWire.getAll();
    output.push({page,
        components:components.map(part => ({id:part.getState_PrimitiveId(), type:part.getState_ComponentType(),
           name:part.getState_Name(), ref:part.getState_Designator(), net:part.getState_Net(),
           x:part.getState_X(), y:part.getState_Y(), value:part.getState_OtherProperty()?.Value ?? null})),
        wires:wires.map(wire => ({id:wire.getState_PrimitiveId(), net:wire.getState_Net(), line:wire.getState_Line()}))});
}
return {projectUuid, pages:output};
