const modelId = "HuggingFaceTB/SmolVLM2-500M-Video-Instruct";
const revision = "7b375e1b73b11138ff12fe22c8f2822d8fe03467";
const weights = {
  "decoder_model_merged_quantized.onnx": 365039344,
  "embed_tokens_quantized.onnx": 47309344,
  "vision_encoder_quantized.onnx": 98966521
};
let loaded;

const send = (kind, detail = {}) => self.postMessage({kind, ...detail});

async function loadModel() {
  if (typeof WebAssembly !== "object" || typeof OffscreenCanvas !== "function") {
    send("unsupported");
    return null;
  }

  const library = await import("./runtime/transformers.min.js");
  library.env.allowLocalModels = false;
  library.env.backends.onnx.wasm.wasmPaths = {
    mjs: new URL("./runtime/ort-wasm-simd-threaded.mjs", self.location.href).href,
    wasm: new URL("./runtime/ort-wasm-simd-threaded.wasm", self.location.href).href
  };
  library.env.backends.onnx.wasm.numThreads = 1;
  const downloads = new Map();
  const total = Object.values(weights).reduce((sum, bytes) => sum + bytes, 0);
  const options = {
    revision,
    progress_callback(event) {
      const name = event.file?.split("/").pop();
      if (!(name in weights)) return;
      if (event.status === "progress") downloads.set(name, Math.min(weights[name], event.loaded ?? 0));
      if (event.status === "done") downloads.set(name, weights[name]);
      send("download", {loaded: Array.from(downloads.values()).reduce((a, b) => a + b, 0), total});
    }
  };
  const [processor, model] = await Promise.all([
    library.AutoProcessor.from_pretrained(modelId, options),
    library.AutoModelForImageTextToText.from_pretrained(modelId, {...options, dtype: "q8", device: "wasm"})
  ]);
  return {library, processor, model};
}

self.addEventListener("message", async ({data}) => {
  try {
    if (!loaded) {
      send("loading");
      loaded = await loadModel();
      if (!loaded) return;
    }
    const {library, processor, model} = loaded;
    const image = await library.RawImage.fromBlob(data.image);
    const prompt = processor.apply_chat_template([
      {role: "user", content: [{type: "image"}, {type: "text", text: data.prompt}]}
    ], {add_generation_prompt: true});
    const inputs = await processor(prompt, [image], {do_image_splitting: false});
    send("generating");
    let firstToken;
    let answer = "";
    const started = performance.now();
    const streamer = new library.TextStreamer(processor.tokenizer, {
      skip_prompt: true,
      skip_special_tokens: true,
      token_callback_function() { firstToken ??= performance.now() - started; },
      callback_function(text) {
        answer += text;
        send("token", {text});
      }
    });
    const generated = await model.generate({
      ...inputs,
      max_new_tokens: data.tokens,
      do_sample: false,
      streamer
    });
    if (!answer.trim()) {
      const completion = generated.tolist()[0].slice(inputs.input_ids.dims[1]);
      answer = processor.tokenizer.decode(completion, {skip_special_tokens: true});
    }
    send("finished", {answer: answer.trim(), elapsed: performance.now() - started, firstToken});
  } catch (error) {
    send("error", {reason: error instanceof Error ? error.message : String(error)});
  }
});
