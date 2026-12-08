const fs = require("node:fs");
const path = require("node:path");

const root = path.resolve(__dirname, "..");
const source = path.join(root, "node_modules/jsoneditor/dist");
const target = path.join(root, "apps/sources/static/vendor/jsoneditor");

fs.mkdirSync(target, { recursive: true });
for (const asset of ["jsoneditor.min.js", "jsoneditor.min.css", "img"]) {
  fs.cpSync(path.join(source, asset), path.join(target, asset), { recursive: true });
}