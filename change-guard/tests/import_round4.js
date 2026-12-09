/* Import only the authored, project-local round-4 exchange fixture. */
const {projectUuid, encoded, destination} = __CLI__.args;
if ((await eda.dmt_Project.getCurrentProjectInfo())?.uuid !== projectUuid
    || !/\/fixture\/\.change-guard-round4\/import-[a-f0-9]{8}$/.test(destination)
    || !encoded || encoded.length > 28000) throw Error("Unexpected round-4 import scope");
const bytes = Uint8Array.from(atob(encoded), character => character.charCodeAt(0));
if (bytes[0] !== 80 || bytes[1] !== 75) throw Error("Invalid exchange package signature");
const file = new File([bytes], "change-guard-cross-page.epro2", {type:"application/zip"});
const imported = await eda.sys_FileManager.importProjectByProjectFile(
    file, "JLCEDA Pro", undefined,
    {operation:"Offline Client Local Path", folderPath:destination, fileFormat:"eprj3"});
return {name:file.name, size:file.size, imported:imported ?? null};
