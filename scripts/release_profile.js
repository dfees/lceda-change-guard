/* The isolated desktop client resolves its profile beside the extracted app. */
const { app } = require("electron");
const fs = require("node:fs");
const path = require("node:path");

const profile = path.resolve(__dirname, "../../../../profile");
const locations = {
    home: profile,
    documents: path.join(profile, "Documents"),
    appData: path.join(profile, "AppData", "Roaming"),
    temp: path.join(profile, "Temp"),
    userData: path.join(profile, "Electron"),
    crashDumps: path.join(profile, "CrashDumps")
};
for (const [name, directory] of Object.entries(locations)) {
    fs.mkdirSync(directory, { recursive: true });
    app.setPath(name, directory);
}
require("./app.js");
