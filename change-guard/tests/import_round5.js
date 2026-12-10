/* Import the generated team-authored fixture in an empty offline editor only. */
const {encoded, destination} = __CLI__.args;
if (await eda.dmt_Project.getCurrentProjectInfo()
    || !/\/fixture\/\.change-guard-round5\/seed-[a-f0-9]{8}$/.test(destination)
    || !encoded || encoded.length > 28000) throw Error("Unexpected round-5 import scope");
const bytes = Uint8Array.from(atob(encoded), character => character.charCodeAt(0));
if (bytes[0] !== 80 || bytes[1] !== 75) throw Error("Invalid exchange package signature");
const project = new File([bytes], "change-guard-round5.epro2", {type:"application/zip"});
const imported = await eda.sys_FileManager.importProjectByProjectFile(
    project, "JLCEDA Pro", undefined,
    {operation:"Offline Client Local Path", folderPath:destination, fileFormat:"eprj3"});
return {imported:imported ?? null};
