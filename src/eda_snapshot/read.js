// LCEDA CLI entry. The Python reader supplies only an operation and a document UUID.
async function reading(read, valid) {
    try {
        const value = await read();
        if (value === undefined || value === null) {
            return {status: "unavailable", reason: "EDA returned no value"};
        }
        if (!valid(value)) {
            return {status: "error", reason: "EDA returned an unexpected value"};
        }
        return {status: "ok", value};
    } catch (error) {
        const reason = String(error);
        const status = error instanceof TypeError && reason.includes("is not a function")
            ? "unsupported" : "error";
        return {status, reason, code: error.code ?? null};
    }
}

async function activate(uuid, currentDocument) {
    const tab = await eda.dmt_EditorControl.openDocument(uuid);
    if (!tab || !await eda.dmt_EditorControl.waitForDocumentReady(tab, 20000)) {
        throw new Error("Document did not become ready: " + uuid);
    }
    await eda.dmt_EditorControl.activateDocument(tab);
    if ((await currentDocument())?.uuid !== uuid) {
        throw new Error("The requested document is not active: " + uuid);
    }
}

async function fileText(file) {
    return file ? {name: file.name, size: file.size, text: await file.text()} : undefined;
}

async function projectTree() {
    const initial = await eda.dmt_Project.getCurrentProjectInfo();
    if (!initial?.uuid || !await eda.dmt_Project.waitForReady(initial.uuid, 5000)) return null;
    const project = await eda.dmt_Project.getCurrentProjectInfo();
    if (project?.uuid !== initial.uuid) return null;
    return {
        ready: true, uuid: project.uuid,
        name: project.name,
        friendlyName: project.friendlyName,
        tree: project.data,
        boardRegistry: await reading(() => eda.dmt_Board.getAllBoardsInfo(), Array.isArray),
    };
}

function reviewFields(component) {
    const properties = component.getState_OtherProperty() ?? {};
    const footprint = component.getState_Footprint();
    return {
        value: properties.Value ?? null,
        dnp: properties.DNP ?? null,
        footprint: footprint?.uuid || footprint?.name
            ? {uuid: footprint.uuid ?? null, name: footprint.name ?? null} : null,
    };
}

async function boardOutline() {
    // EPCB_LayerId.BOARD_OUTLINE is 11 in the installed public API.
    const layer = 11;
    const polylines = await eda.pcb_PrimitivePolyline.getAll(undefined, layer);
    const lines = await eda.pcb_PrimitiveLine.getAll(undefined, layer);
    if (!Array.isArray(polylines) || !Array.isArray(lines)) return undefined;
    const contours = polylines.map(item => ({
        id: item.getState_PrimitiveId(),
        source: item.getState_Polygon()?.getSource() ?? null,
    }));
    return {layer, contours, lineCount: lines.length};
}

async function schematicPage(uuid) {
    await activate(uuid, () => eda.dmt_Schematic.getCurrentSchematicPageInfo());
    return reading(async () => {
        const components = await eda.sch_PrimitiveComponent.getAll(undefined, false);
        if (!Array.isArray(components)) return components;
        const rows = [];
        for (const component of components) {
            const id = component.getState_PrimitiveId();
            const pins = await reading(async () => {
                const pins = await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(id);
                return Array.isArray(pins) ? pins.map(pin => ({
                    id: pin.getState_PrimitiveId(),
                    number: pin.getState_PinNumber(),
                    name: pin.getState_PinName(),
                    noConnect: pin.getState_NoConnected(),
                })) : pins;
            }, Array.isArray);
            rows.push({
                id, designator: component.getState_Designator(),
                name: component.getState_Name(), type: component.getState_ComponentType(),
                uniqueId: component.getState_UniqueId(),
                includeInBom: component.getState_AddIntoBom(),
                includeInPcb: component.getState_AddIntoPcb(),
                ...reviewFields(component), subPart: component.getState_SubPartName() ?? null,
                pins,
            });
        }
        return rows;
    }, Array.isArray);
}

const isTextFile = file => typeof file.text === "string" && file.text.trim() !== "";

async function schematicExports(uuid) {
    await activate(uuid, () => eda.dmt_Schematic.getCurrentSchematicPageInfo());
    const netlist = await reading(async () => fileText(
        await eda.sch_ManufactureData.getNetlistFile("stage2", "JLCEDA")), isTextFile);
    const protel = await reading(async () => fileText(
        await eda.sch_ManufactureData.getNetlistFile("stage2", "Protel2")), isTextFile);
    const bom = await reading(async () => fileText(
        await eda.sch_ManufactureData.getBomFile("stage2", "csv")), isTextFile);
    return {netlist, protel, bom};
}

function padData(pad) {
    return {
        id: pad.getState_PrimitiveId(),
        number: pad.getState_PadNumber(),
        net: pad.getState_Net(),
    };
}

async function pcbDocument(uuid) {
    await activate(uuid, () => eda.dmt_Pcb.getCurrentPcbInfo());
    const components = await reading(async () => {
        const components = await eda.pcb_PrimitiveComponent.getAll();
        if (!Array.isArray(components)) return components;
        const rows = [];
        for (const component of components) {
            const id = component.getState_PrimitiveId();
            const pads = await reading(async () => {
                const pads = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id);
                return Array.isArray(pads) ? pads.map(pad => ({
                    ...padData(pad),
                    parentId: pad.getState_ParentComponentPrimitiveId(),
                })) : pads;
            }, Array.isArray);
            rows.push({
                id, designator: component.getState_Designator(),
                name: component.getState_Name(), uniqueId: component.getState_UniqueId(),
                includeInBom: component.getState_AddIntoBom(), ...reviewFields(component), pads,
            });
        }
        return rows;
    }, Array.isArray);
    const pads = await reading(async () => {
        const raw = await eda.pcb_PrimitivePad.getAll();
        return Array.isArray(raw) ? raw.map(padData) : raw;
    }, Array.isArray);
    const netNames = await reading(() => eda.pcb_Net.getAllNetsName(), Array.isArray);
    const bom = await reading(async () => fileText(
        await eda.pcb_ManufactureData.getBomFile("stage2", "csv")), isTextFile);
    const outline = await reading(boardOutline, value => Array.isArray(value.contours));
    return {components, pads, netNames, bom, outline};
}

const {operation, uuid} = __CLI__.args;
switch (operation) {
    case "tree": return await projectTree();
    case "page": return await schematicPage(uuid);
    case "exports": return await schematicExports(uuid);
    case "pcb": return await pcbDocument(uuid);
    default: throw new Error("Unknown Stage 2 operation");
}
