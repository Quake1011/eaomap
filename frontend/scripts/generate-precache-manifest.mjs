import { createHash } from "node:crypto";
import { readFile, readdir, writeFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const projectRoot = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const outputDirectory = resolve(projectRoot, "app/static/modern");
const assetDirectory = resolve(outputDirectory, "assets");
const assetNames = await readdir(assetDirectory);
const buildAssets = assetNames.filter((name) => /\.(?:css|js)$/i.test(name)).sort();
// The static logo is selected via <picture srcset>, outside the worker's src/href scan.
const publicAssets = [...buildAssets, ...assetNames.filter((name) => /^united-russia-.*\.svg$/i.test(name))]
  .filter((name) => !/^AdminApp-/i.test(name))
  .sort();

for (const requiredPrefix of ["index-", "MapCanvas-"]) {
  if (!publicAssets.some((name) => name.startsWith(requiredPrefix) && name.endsWith(".js"))) {
    throw new Error(`Production bundle is missing the ${requiredPrefix} JavaScript chunk.`);
  }
}

if (!publicAssets.some((name) => name.startsWith("index-") && name.endsWith(".css"))) {
  throw new Error("Production bundle is missing the public stylesheet.");
}

const manifest = publicAssets.map((name) => `/static/modern/assets/${name}`);
const workerSource = await readFile(resolve(projectRoot, "frontend/public/sw.js"), "utf8");
const indexPath = resolve(outputDirectory, "index.html");
const indexHtml = await readFile(indexPath, "utf8");
const themeSource = await readFile(resolve(assetDirectory, "site-theme-v1.js"), "utf8");
const buildVersion = createHash("sha256")
  .update([...buildAssets, themeSource, workerSource, indexHtml].join("\n"))
  .digest("hex")
  .slice(0, 12);
const cacheSequence = `${Date.now()}-${buildVersion}`;
const builtWorker = workerSource
  .replaceAll("__EAO_BUILD_VERSION__", buildVersion)
  .replaceAll("__EAO_CACHE_SEQUENCE__", cacheSequence);
if (builtWorker.includes("__EAO_")) {
  throw new Error("The service worker build metadata could not be generated.");
}
const versionMeta = `<meta name="eao-build-version" content="${buildVersion}" />`;
const versionedHtml = /<meta name="eao-build-version"[^>]*>/i.test(indexHtml)
  ? indexHtml.replace(/<meta name="eao-build-version"[^>]*>/i, versionMeta)
  : indexHtml.replace(/<\/head>/i, `  ${versionMeta}\n</head>`);
if (versionedHtml === indexHtml && !indexHtml.includes(versionMeta)) {
  throw new Error("The app build version could not be added to the production HTML.");
}
await writeFile(indexPath, versionedHtml, "utf8");
await writeFile(resolve(outputDirectory, "sw.js"), builtWorker, "utf8");
await writeFile(
  resolve(outputDirectory, "precache-manifest.json"),
  `${JSON.stringify(manifest, null, 2)}\n`,
  "utf8",
);
