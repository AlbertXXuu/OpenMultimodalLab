# OpenMultimodalLab browser workbench

The website route is `https://alvenx.com/demos/openmultimodallab/run/`. Choose a published task or upload a PNG, JPEG, or WebP image, edit the prompt, then run the model in this browser. The model is SmolVLM2 500M at revision `7b375e1b73b11138ff12fe22c8f2822d8fe03467`, the same revision selected by the Python Studio. This browser mode runs the official q8 ONNX export with the local WebAssembly CPU runtime and measures its own generation. The full Python Studio provides the local video, Qwen and report workflows.

The first model run may fetch 511,315,209 bytes of official weights plus the website-hosted browser runtime. It needs WebAssembly and offscreen canvas. Browser scoring of the published sample answers uses the matching scorer from `metrics.py` and runs without loading the model. Both inference and scoring keep prompt and input data in the page process and its worker.

## Stage the website files

1. Serve this directory at `/demos/openmultimodallab/run/` with the current website’s shared assets at `/demos/shared/`.
2. Obtain and extract npm package `@huggingface/transformers@4.3.2` and `onnxruntime-web@1.31.0-dev.20260914-8d85527a0` into separate temporary directories. Use `npm pack` with the exact package versions.
3. Run `node prepare-runtime.mjs EXTRACTED_TRANSFORMERS EXTRACTED_ONNX ROUTE_DIRECTORY` from the source checkout. Serve the generated `runtime/` folder alongside `model.worker.js`.
4. Verify the browser at 390 px and desktop. With network available, click Run and wait for a nonempty generated response. Use the sample prompts to verify that scoring handles both correct and incorrect answers independently of model loading.

The three sample records and images are drawn from `examples/tasks/synthetic-v1.1.jsonl` and `examples/tasks/synthetic-docs-v1.jsonl`. The hosted page imports the same shared AlvenX header optics as the other demo routes.
