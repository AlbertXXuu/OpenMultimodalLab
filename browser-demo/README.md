# OpenMultimodalLab browser workbench

The website route is `https://alvenx.com/demos/openmultimodallab/run/`. Choose a published task or upload a PNG, JPEG, or WebP image, edit the prompt, then run the model in this browser. The model is SmolVLM2 500M at revision `7b375e1b73b11138ff12fe22c8f2822d8fe03467`, the same revision selected by the Python Studio. This browser mode runs the official q8 ONNX export with the local WebAssembly CPU runtime and measures its own generation. The full Python Studio provides the local video, Qwen and report workflows.

The first model run may fetch 511,315,209 bytes of official weights plus the website-hosted browser runtime. It needs WebAssembly and offscreen canvas. Inference keeps the prompt and image in the page and its worker. **Score answer** applies the corresponding `metrics.py` rule to the selected published sample without loading the model. **Reset sample** restores that sample's image, exact prompt, and default token limit and clears its entries and results. The [frozen comparison](../docs/reports/v1.0.0-candidate/report.md) reports the separate Python benchmark using the fixed two-model evaluation grid.

## Stage the website files

1. Serve this directory at `/demos/openmultimodallab/run/` with the website's shared assets at `/demos/shared/`. The shared `language.js` resolves the explicit language choice. A fresh session starts in English. Sample prompts retain their published English text.
2. Obtain and extract npm package `@huggingface/transformers@4.3.2` and `onnxruntime-web@1.31.0-dev.20260914-8d85527a0` into separate temporary directories. Use `npm pack` with the exact package versions.
3. Run `node prepare-runtime.mjs EXTRACTED_TRANSFORMERS EXTRACTED_ONNX ROUTE_DIRECTORY` from the source checkout. Serve the generated `runtime/` folder alongside `model.worker.js`.
4. Verify 320 px, 390 px, and desktop in a real browser. Check both languages, test a blank answer after a successful score, and reset an edited sample. With network available, click **Run in browser** and wait for a nonempty generated response.

The three sample records and images are drawn from `examples/tasks/synthetic-v1.1.jsonl` and `examples/tasks/synthetic-docs-v1.jsonl`. The hosted page imports the same shared AlvenX header optics as the other demo routes.
