/* Read only the active PCB copper geometry and an independent primitive census. */
const {projectUuid, pcbUuid} = __CLI__.args;
const editor = eda.dmt_EditorControl;
const tab = await editor.openDocument(pcbUuid);
if (!tab || !await editor.waitForDocumentReady(tab, 20000)) throw Error("PCB unavailable");
await editor.activateDocument(tab);
async function context() {
    return {projectUuid: (await eda.dmt_Project.getCurrentProjectInfo())?.uuid,
            pcbUuid: (await eda.dmt_Pcb.getCurrentPcbInfo())?.uuid};
}
const before = await context();
if (before.projectUuid !== projectUuid || before.pcbUuid !== pcbUuid) throw Error("Wrong PCB context");
function needArray(items) {
    if (!Array.isArray(items)) throw Error("Native collection was unavailable");
    return items;
}
async function read(action) {
    try { return {status:"ok", value:await action()}; }
    catch (error) { return {status:"unavailable", reason:String(error)}; }
}
const id = row => row.getState_PrimitiveId();
const raw = {before, units:"mil"};
raw.layers = await read(() => eda.pcb_Layer.getAllLayers());
raw.stackup = await read(() => eda.pcb_Layer.getStackup());
raw.pads = await read(async () => needArray(await eda.pcb_PrimitivePad.getAll()).map(row => ({
    id:id(row), layer:row.getState_Layer(), number:row.getState_PadNumber(), net:row.getState_Net() ?? null,
    x:row.getState_X(), y:row.getState_Y(), rotation:row.getState_Rotation(), shape:row.getState_Pad(),
    hole:row.getState_Hole() ?? null, metallized:row.getState_Metallization() ?? null,
    special:row.getState_SpecialPad() ?? null, padType:row.getState_PadType() ?? null
})));
raw.tracks = await read(async () => {
    const tracks = [];
    for (const layer of [1,2]) {
        for (const row of needArray(await eda.pcb_PrimitiveLine.getAll(undefined, layer))) {
            tracks.push({id:id(row), layer:row.getState_Layer(), net:row.getState_Net() ?? null,
                         a:[row.getState_StartX(),row.getState_StartY()], b:[row.getState_EndX(),row.getState_EndY()],
                         width:row.getState_LineWidth()});
        }
    }
    return tracks;
});
raw.vias = await read(async () => needArray(await eda.pcb_PrimitiveVia.getAll()).map(row => ({
    id:id(row), x:row.getState_X(), y:row.getState_Y(), diameter:row.getState_Diameter(),
    drill:row.getState_HoleDiameter(), viaType:row.getState_ViaType(), blindRule:row.getState_DesignRuleBlindViaName() ?? null,
    net:row.getState_Net() ?? null
})));
raw.pours = await read(async () => {
    const rows = [];
    for (const layer of [1,2]) {
        for (const row of needArray(await eda.pcb_PrimitivePour.getAll(undefined, layer))) {
            const polygon = row.getState_ComplexPolygon();
            const source = typeof polygon?.getSourceStrictComplex === "function" ? polygon.getSourceStrictComplex()
                : typeof polygon?.getSource === "function" ? polygon.getSource() : null;
            const parts = Array.isArray(source) && typeof source[0] === "string" ? [source] : source;
            rows.push({
                id:id(row), layer:row.getState_Layer(), net:row.getState_Net() ?? null,
                name:row.getState_PourName(), polygon:parts,
                fillMethod:row.getState_PourFillMethod(), priority:row.getState_PourPriority(),
                preserveIslands:row.getState_PreserveSilos(), width:row.getState_LineWidth()
            });
        }
    }
    return rows;
});
raw.census = await read(async () => {
    const result = {};
    for (const layer of [1,2,12]) {
        const items = [];
        let cursor, hasMore;
        do {
            const response = await eda.pcb_Primitive.findPrimitives({layers:[layer], limit:200, cursor});
            items.push(...needArray(response?.items));
            hasMore = response.hasMore;
            if (typeof hasMore !== "boolean" || (hasMore && (!response.nextCursor || response.nextCursor === cursor)))
                throw Error("Native copper census pagination incomplete");
            cursor = response.nextCursor;
            if (items.length > 2000) throw Error("Copper object limit exceeded");
        } while (hasMore);
        result[layer] = items;
    }
    return result;
});
raw.after = await context();
if (raw.after.projectUuid !== projectUuid || raw.after.pcbUuid !== pcbUuid) throw Error("PCB changed during capture");
return raw;
