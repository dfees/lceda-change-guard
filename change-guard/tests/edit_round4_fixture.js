/* Intended fault injection for the isolated four-device test design only. */
const {projectUuid, pages, schematicUuid, pcbUuid, mode} = __CLI__.args;
const editor = eda.dmt_EditorControl, sch = eda.sch_PrimitiveComponent, pcb = eda.pcb_PrimitiveComponent;
function need(ok, message) { if (!ok) throw Error(message); }
function one(items, name) { need(items.length === 1, "Expected unique " + name); return items[0]; }
async function activate(uuid, getter) {
    const tab = await editor.openDocument(uuid);
    need(tab && await editor.waitForDocumentReady(tab, 20000), "Document unavailable");
    await editor.activateDocument(tab);
    need((await getter())?.uuid === uuid
        && (await eda.dmt_Project.getCurrentProjectInfo())?.uuid === projectUuid, "Document or project scope drift");
}
const schPage = () => eda.dmt_Schematic.getCurrentSchematicPageInfo();
const pcbInfo = () => eda.dmt_Pcb.getCurrentPcbInfo();
const prototype = [["R7","10k"],["R2","22k"],["C12","100nF"],["R8","33k"]];
const changes = {R7:["10k","12k"], C12:["100nF","220nF"]};
need(pages.length === 2 && ["prepare","prepare-owned","pass","pass-owned","t2","t2-owned","t2-value","t2-value-owned","t3","t3-cleanup","t3-resync","t2-merge","t2-merge-route"].includes(mode), "Unregistered mode or fixture");
const ref = row => row.getState_Designator();
const id = row => row.getState_PrimitiveId();
const result = {mode};
async function setValue(api, components, name, before, value) {
    const part = one(components.filter(c => ref(c) === name), name);
    const props = part.getState_OtherProperty() ?? {};
    if (before !== null) need(props.Value === before, "Unexpected old value " + name);
    await api.modify(id(part), {otherProperty: {...props, Value:value}});
    need((await api.get(id(part)))?.getState_OtherProperty()?.Value === value, "Value save failed on " + (api === sch ? "schematic " : "PCB ") + name);
    return {ref:name, before:props.Value ?? null, after:value};
}
async function schematicReady() {
    need(await eda.sch_Document.save() === true, "Schematic did not save");
    need((await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:20000}))?.ok, "Schematic did not synchronize");
}
async function topTracks() { return await eda.pcb_PrimitiveLine.getAll(undefined, 1); }
const same = (value, wanted) => Math.abs(value - wanted) < 0.06;
if (mode === "t3-resync") {
    // The test split has already been saved. Reopen and request a fresh native import.
    await activate(pcbUuid, pcbInfo);
    need(await eda.pcb_Document.importChanges(schematicUuid, true) === true, "T3 reopen sync failed");
    need(await eda.pcb_Document.save() === true, "T3 reopen sync did not save");
    return {applied:true, mode};
}
if (mode === "t2-merge-route") {
    // Restore the authored LINK routing only after the merged pad nets persist.
    await activate(pcbUuid, pcbInfo);
    const local = (await topTracks()).filter(row => same(row.getState_StartY(),120)
        && same(row.getState_EndY(),120)
        && Math.min(row.getState_StartX(),row.getState_EndX()) >= 177.50
        && Math.max(row.getState_StartX(),row.getState_EndX()) <= 320.40);
    need(local.length && local.every(row => ["LINK","LINK_PAGE2"].includes(row.getState_Net())),
         "Unexpected traces in the merge branch");
    const ends = local.flatMap(row => [row.getState_StartX(),row.getState_EndX()]);
    need(same(Math.min(...ends),177.56) && same(Math.max(...ends),320.34),
         "Persisted merge branch has unexpected ends");
    for (const name of ["C12","R8"]) {
        const part = one((await pcb.getAll()).filter(row => ref(row) === name), "PCB " + name);
        const pad = one((await pcb.getAllPinsByPrimitiveId(id(part))).filter(row => row.getState_PadNumber() === "2"), name + ".2");
        need(pad.getState_Net() === "LINK", "Merged pad net not synchronized on " + name);
    }
    const existing = (await topTracks()).filter(row => same(row.getState_StartX(),280) && same(row.getState_EndX(),280)
        && Math.abs(row.getState_StartY() - row.getState_EndY()) === 120);
    need(!existing.length, "Merge bridge already exists");
    need(await eda.pcb_PrimitiveLine.delete(local.map(id)) === true, "Previous branch removal failed");
    const restored = [];
    for (const points of [[177.56,120,280,120],[280,120,320.34,120],[280,120,280,240]]) {
        const track = await eda.pcb_PrimitiveLine.create("LINK",1,...points,10,false);
        need(track?.getState_Net() === "LINK", "Native merge route creation failed");
        restored.push(id(track));
    }
    need(await eda.pcb_Document.save() === true, "Merge route save failed");
    return {applied:true, mode, removed:local.map(id), restored};
}
if (mode === "t3-cleanup") {
    // PCB synchronization can leave former-net tracks in the persisted native design.
    // In a fresh session remove only the two exact stale segments and retain the new route.
    await activate(pcbUuid, pcbInfo);
    const local = (await topTracks()).filter(row => same(row.getState_StartY(),120)
        && same(row.getState_EndY(),120)
        && Math.min(row.getState_StartX(),row.getState_EndX()) >= 177.50
        && Math.max(row.getState_StartX(),row.getState_EndX()) <= 320.40);
    const active = local.filter(row => row.getState_Net() === "LINK_PAGE2");
    const stale = local.filter(row => row.getState_Net() === "LINK");
    need(active.length >= 1 && [0,2].includes(stale.length) && active.length+stale.length === local.length,
         "Cleanup did not match duplicated P2-local traces");
    const ends = active.flatMap(row => [row.getState_StartX(),row.getState_EndX()]);
    need(same(Math.min(...ends),177.56) && same(Math.max(...ends),320.34),
         "Persisted new-net P2 track does not terminate at both expected pads");
    if (stale.length) need(await eda.pcb_PrimitiveLine.delete(stale.map(id)) === true, "Stale tracks not deleted");
    need(await eda.pcb_Document.save() === true, "Cleanup PCB did not save");
    return {applied:true, mode, removedFormerNetTracks:stale.map(id), retainedNewNetTracks:active.map(id)};
}
if (["prepare","prepare-owned","pass","pass-owned","t2","t2-owned","t2-value","t2-value-owned"].includes(mode)) {
    const prepare = ["prepare","prepare-owned"].includes(mode);
    const syncOwnedValues = !prepare && mode.endsWith("-owned");
    const kind = mode.replace(/-owned$/, "");
    const edits = prepare ? prototype :
        (kind === "pass" ? prototype.filter(([name]) => name === "R7") :
         prototype.filter(([name]) => changes[name]));
    result.schematic = [];
    for (const page of pages) {
        await activate(page, schPage);
        const components = await sch.getAll(undefined, false);
        for (const [name,value] of edits) {
            if (!components.some(part => ref(part) === name)) continue;
            const [before, after] = prepare ? [null, value] : changes[name];
            result.schematic.push(await setValue(sch, components, name, before, after));
        }
        await schematicReady();
    }
    await activate(pcbUuid, pcbInfo);
    let components = await pcb.getAll();
    if (mode === "prepare-owned") {
        for (const [name] of prototype) {
            const part = one(components.filter(c => c.getState_UniqueId() === name.toLowerCase()), "owned PCB " + name);
            if (ref(part) !== name) await pcb.modify(id(part), {designator:name});
        }
        need(await eda.pcb_Document.save() === true, "Owned PCB part bindings did not save");
        need(await eda.pcb_Document.importChanges(schematicUuid, true) === true, "Owned PCB binding sync failed");
        components = await pcb.getAll();
    }
    result.pcb = [];
    if (syncOwnedValues) {
        const oldValues = edits.map(([name]) => {
            const original = one(components.filter(c => ref(c) === name), "PCB " + name);
            const before = original.getState_OtherProperty()?.Value;
            need(before === changes[name][0], "Unexpected PCB old value " + name);
            return {ref:name, before};
        });
        need(await eda.pcb_Document.importChanges(schematicUuid, true) === true, "Owned PCB value sync failed");
        components = await pcb.getAll();
        result.pcb = oldValues.map(row => {
            const updated = one(components.filter(c => ref(c) === row.ref), "PCB " + row.ref);
            return {...row, after:updated.getState_OtherProperty()?.Value ?? null};
        });
    } else {
        for (const [name,value] of edits) {
            const [before, after] = prepare ? [null, value] : changes[name];
            result.pcb.push(await setValue(pcb, components, name, before, after));
        }
    }
    need(result.schematic.length === edits.length && result.pcb.length === edits.length, "Fixture edited wrong part count");
    if (prepare) {
        need(await eda.pcb_Document.importChanges(schematicUuid, true) === true, "Baseline PCB sync failed");
    } else if (kind === "t2") {
        const r7 = one(components.filter(part => ref(part) === "R7"), "PCB R7");
        const pads = await pcb.getAllPinsByPrimitiveId(id(r7));
        const first = one(pads.filter(pad => pad.getState_PadNumber() === "1"), "R7.1");
        const second = one(pads.filter(pad => pad.getState_PadNumber() === "2"), "R7.2");
        need(first.getState_Net() === "RETURN" && second.getState_Net() === "LINK"
            && first.getState_Layer() === 1 && second.getState_Layer() === 1, "T2 pad scope changed");
        // Deliberately keep the existing pad net names while physically joining their copper.
        const track = await eda.pcb_PrimitiveLine.create("LINK", 1, first.getState_X(), first.getState_Y(),
                            second.getState_X(), second.getState_Y(), 10, false);
        need(track, "Physical T2 short was not created");
        result.bridge = {id:id(track), pads:[id(first), id(second)], padNames:["R7.1","R7.2"], existingNets:["RETURN","LINK"]};
    }
    need(await eda.pcb_Document.save() === true, "PCB did not save");
} else {
    await activate(pages[1], schPage);
    const components = await sch.getAll(undefined, false);
    need(components.some(part => ref(part) === "C12") && components.some(part => ref(part) === "R8"), "Wrong T3 destination page");
    const [oldNet, renamed] = mode === "t2-merge" ? ["LINK_PAGE2","LINK"] : ["LINK","LINK_PAGE2"];
    const port = one(components.filter(part => part.getState_ComponentType() === "netport"
        && part.getState_Name() === oldNet && part.getState_Net() === oldNet), "P2 port " + oldNet);
    const wire = one((await eda.sch_PrimitiveWire.getAll()).filter(row => row.getState_Net() === oldNet), "P2 wire " + oldNet);
    const oldPortId = id(port);
    const placement = [port.getState_X(), port.getState_Y(), port.getState_Rotation(), port.getState_Mirror()];
    const original = wire.getState_Line();
    const points = [];
    for (let index = 0; index < original.length; index += 2) {
        if (original[index] !== points.at(-2) || original[index + 1] !== points.at(-1))
            points.push(original[index], original[index + 1]);
    }
    let newWireId = id(wire);
    if (mode === "t2-merge")
        need(await eda.sch_PrimitiveWire.delete(newWireId) === true, "Could not detach the former split wire");
    need(await sch.delete(oldPortId) === true, "Could not remove the test P2 port");
    let replacement;
    try {
        replacement = await sch.createNetPort("BI", renamed, ...placement);
    } catch (error) {
        throw Error("P2 native network port creation: " + error.message);
    }
    need(replacement?.getState_Name() === renamed, "Native replacement link port unavailable");
    if (mode === "t3") {
        const wireEdit = wire.toAsync();
        wireEdit.setState_Net(renamed);
        await wireEdit.done();
    }
    if (mode === "t2-merge" || (await eda.sch_PrimitiveWire.get(newWireId))?.getState_Net() !== renamed) {
        if (mode === "t3")
            need(await eda.sch_PrimitiveWire.delete(newWireId) === true, "Could not replace the test P2 wire");
        let newWire;
        try {
            // In the inverse direction let the connected port supply its net.
            newWire = mode === "t2-merge" ? await eda.sch_PrimitiveWire.create(points) :
                await eda.sch_PrimitiveWire.create(points, renamed);
        } catch (error) {
            throw Error("P2 native network wire creation: " + error.message);
        }
        need(newWire, "Native replacement link wire unavailable");
        newWireId = id(newWire);
    }
    need((await eda.sch_PrimitiveWire.get(newWireId))?.getState_Net() === renamed, "Native wire net did not rename");
    await schematicReady();
    await activate(pcbUuid, pcbInfo);
    if (mode === "t2-merge") {
        need(await eda.pcb_Document.importChanges(schematicUuid, true) === true, "Merged PCB net synchronization failed");
        need(await eda.pcb_Document.save() === true, "Merged PCB nets did not save");
        return {applied:true, mode, oldNet, renamed, oldPort:oldPortId, port:id(replacement), wire:newWireId};
    }
    const bridge = one((await topTracks()).filter(row => same(row.getState_StartX(),280) && same(row.getState_EndX(),280)
        && Math.abs(row.getState_StartY() - row.getState_EndY()) === 120), "PCB cross-page bridge");
    const lineGeometry = row => [row.getState_StartX(), row.getState_StartY(),
        row.getState_EndX(), row.getState_EndY()];
    const oldLocal = (await topTracks()).filter(row => same(row.getState_StartY(),120)
        && same(row.getState_EndY(),120) && row.getState_Net() === "LINK");
    need(oldLocal.length === 2, "Wrong original P2-local tracks");
    need(await eda.pcb_PrimitiveLine.delete(id(bridge)) === true, "T3 bridge removal failed");
    need(await eda.pcb_Document.importChanges(schematicUuid, true) === true, "T3 PCB net synchronization failed");
    const padsAfter = {};
    for (const name of ["C12","R8"]) {
        const part = one((await pcb.getAll()).filter(row => ref(row) === name), "PCB " + name);
        const pad = one((await pcb.getAllPinsByPrimitiveId(id(part))).filter(row => row.getState_PadNumber() === "2"), name + ".2");
        padsAfter[name] = pad.getState_Net() ?? null;
    }
    const observed = padsAfter.C12 && padsAfter.C12 === padsAfter.R8 && padsAfter.C12 !== "LINK";
    const routeNet = observed ? padsAfter.C12 : renamed;
    const localTracks = [];
    for (const original of oldLocal) {
        const points = lineGeometry(original);
        const possible = (await topTracks()).filter(row => {
            const here = lineGeometry(row);
            return here.every((value, i) => same(value, points[i])) ||
                here.every((value, i) => same(value, points[(i+2)%4]));
        });
        need(possible.length <= 1, "Ambiguous P2-local track after native synchronization");
        let track = possible[0];
        if (track && track.getState_Net() !== routeNet) {
            need(await eda.pcb_PrimitiveLine.delete(id(track)) === true, "Could not replace former-net P2 track");
            track = null;
        }
        if (!track) track = await eda.pcb_PrimitiveLine.create(routeNet, 1, ...points, original.getState_LineWidth(), false);
        need(track, "Could not preserve locally routed P2 branch");
        const reloaded = await eda.pcb_PrimitiveLine.get(id(track));
        localTracks.push({id:id(track), readbackNet:reloaded?.getState_Net() ?? null});
    }
    need(await eda.pcb_Document.save() === true, "T3 PCB did not save");
    result.split = {oldPort:oldPortId, port:id(replacement), oldWire:id(wire), wire:newWireId, before:"LINK", after:renamed, removedBridge:id(bridge),
                    localTracks, padsAfter, routeNet};
}
return {...result, applied:true};
