import { mkdir, readFile, readdir, writeFile } from "node:fs/promises";
import { dirname, join, relative, resolve } from "node:path";
import { minifySync } from "rolldown/experimental";
import { transform } from "lightningcss";

// Keep classic scripts in their original scope. The React bundles are already built by Vite.
const root = resolve("app/static");
const target = process.argv[2];
for (const file of await readdir(root, {recursive: true, withFileTypes: true})) {
  if (!file.isFile()) continue;
  const path = join(file.parentPath, file.name);
  const name = relative(root, path).replaceAll("\\", "/");
  if (name.startsWith("modern/") && !["modern/sw.js", "modern/assets/site-theme-v1.js"].includes(name)) continue;
  const data = await readFile(path);
  let code;
  if (name.endsWith(".js")) {
    const result = minifySync(name, data.toString(), {module: false, mangle: false, compress: false});
    if (result.errors.length) throw new Error(result.errors.join("\n"));
    code = result.code;
  } else if (name.endsWith(".css")) {
    code = transform({ filename: name, code: data, minify: true }).code;
  } else {
    throw new Error("Unclassified static asset " + name);
  }
  const dest = join(target, name);
  await mkdir(dirname(dest), {recursive: true});
  await writeFile(dest, code);
}
