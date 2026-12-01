import {copyFile, mkdir, readFile} from "node:fs/promises";
import {join} from "node:path";

const [transformers, onnx, route] = process.argv.slice(2);
if (!transformers || !onnx || !route) {
  throw new Error("Usage: node prepare-runtime.mjs EXTRACTED_TRANSFORMERS EXTRACTED_ONNX ROUTE_DIRECTORY");
}
for (const [directory, version] of [[transformers, "4.3.2"], [onnx, "1.31.0-dev.20260914-8d85527a0"]]) {
  const metadata = JSON.parse(await readFile(join(directory, "package.json"), "utf8"));
  if (metadata.version !== version) throw new Error(`Expected ${metadata.name} version ${version}`);
}
const runtime = join(route, "runtime");
await mkdir(runtime, {recursive: true});
const copy = (source, file, target = file) => copyFile(join(source, file), join(runtime, target));
await Promise.all([
  copy(transformers, "dist/transformers.min.js", "transformers.min.js"),
  copy(transformers, "LICENSE", "transformers-LICENSE.txt"),
  copy(onnx, "dist/ort-wasm-simd-threaded.mjs", "ort-wasm-simd-threaded.mjs"),
  copy(onnx, "dist/ort-wasm-simd-threaded.wasm", "ort-wasm-simd-threaded.wasm"),
  copy(import.meta.dirname, "onnxruntime-LICENSE.txt", "onnxruntime-LICENSE.txt"),
  copy(import.meta.dirname, "third-party-notices.md", "third-party-notices.md")
]);
