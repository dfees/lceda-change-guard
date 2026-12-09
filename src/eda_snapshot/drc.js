// An invocation checks one active schematic page or one PCB.
async function captured(operation) {
    try {
        const value = await operation();
        return value === undefined ? {ok: false, code: "NO_RETURN", message: "No value returned"}
            : {ok: true, value};
    } catch (error) {
        const message = String(error);
        return {ok: false, code: error.code ?? null, message,
            unsupported: error instanceof TypeError && message.includes("is not a function")};
    }
}

const input = __CLI__.args;
const schematic = input.kind === "schematic";
if (!schematic && input.kind !== "pcb") throw new Error("Invalid DRC document type");

const currentDocument = schematic ? () => eda.dmt_Schematic.getCurrentSchematicPageInfo()
    : () => eda.dmt_Pcb.getCurrentPcbInfo();
async function context() {
    const project = await eda.dmt_Project.getCurrentProjectInfo();
    const document = await currentDocument();
    return {
        projectUuid: project?.uuid ?? null,
        documentUuid: document?.uuid ?? null,
        parentSchematicUuid: document?.parentSchematicUuid ?? null,
        parentBoardName: document?.parentBoardName ?? null,
    };
}
function isRequested(ctx) {
    return ctx.projectUuid === input.projectUuid && ctx.documentUuid === input.uuid
        && (schematic ? ctx.parentSchematicUuid === input.schematicUuid
            : ctx.parentBoardName === input.boardName);
}

const result = {kind: input.kind, requested: input, strict: true, userInterface: false};
result.tabId = (await eda.dmt_EditorControl.openDocument(input.uuid)) ?? null;
if (!result.tabId) return {...result, stopped: "openDocument"};
result.documentReady = await eda.dmt_EditorControl.waitForDocumentReady(result.tabId, 20000);
if (result.documentReady !== true) return {...result, stopped: "waitForDocumentReady"};
result.activated = await eda.dmt_EditorControl.activateDocument(result.tabId);
result.before = await context();
if (!isRequested(result.before)) return {...result, stopped: "activeDocument"};
if (schematic) {
    result.synchronization = await captured(() =>
        eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 20000}));
    if (result.synchronization.value?.ok !== true) return {...result, stopped: "documentSynchronization"};
}
const drc = schematic ? eda.sch_Drc : eda.pcb_Drc;
if (!drc || typeof drc.check !== "function") return {...result, stopped: "unsupported"};
result.gate = await captured(() => drc.check(true, false, false));
result.verbose = await captured(() => drc.check(true, false, true));
if (!schematic) {
    result.afterCheck = await captured(() => drc.getDrcResult());
    result.detailed = await captured(() => drc.checkDetailed({includeGroups: true}));
}
result.after = await context();
result.contextVerified = isRequested(result.before) && isRequested(result.after);
return result;
