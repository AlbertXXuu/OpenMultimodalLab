import {scoreAnswer} from "./scoring.js";
import {samples} from "./fixtures.js";
import {bindDemoLanguageLinks, demoLocale} from "../../shared/language.js";

const $ = id => document.getElementById(id);
const locale = demoLocale();
const chinese = locale === "zh-CN";
const phrase = (english, translation) => chinese ? translation : english;
const translations = {
  skip: "跳到内容", reports: "冻结结果", menu: "菜单", title: "浏览器模型工作台",
  intro: "在浏览器中用 SmolVLM2 500M 分析示例或你自己的图片。",
  input: "输入", sample: "示例任务", preview: "提供给模型的图片。", upload: "使用自己的图片",
  "choose-image": "选择图片",
  prompt: "提示词（示例原文为英文）", controls: "生成参数", tokens: "最多生成词元",
  download: "首次运行约需下载 488 MiB 模型权重。模型在此设备上运行，图片和提示词保留在浏览器中。",
  run: "在浏览器中运行", cancel: "取消", reset: "重置示例", result: "模型回答", ready: "就绪",
  elapsed: "生成用时", first: "首个词元", check: "检查示例答案",
  "check-note": "按所选已发布示例的规则给短答评分。评分无需加载模型。",
  answer: "示例答案", score: "评分", local: "在本机运行完整 Studio", source: "浏览器工作台源码"
};

if (chinese) {
  document.title = "OpenMultimodalLab 浏览器工作台 · AlvenX";
  document.querySelectorAll("[data-label]").forEach(element => {
    element.textContent = translations[element.dataset.label];
  });
  for (const nav of document.querySelectorAll("header nav")) nav.setAttribute("aria-label", "工作台导航");
  document.querySelector("[data-alvenx-home]").setAttribute("aria-label", "AlvenX，返回顶部");
}
document.documentElement.lang = locale;
bindDemoLanguageLinks(locale);
for (const link of document.querySelectorAll("[data-reports-link]")) link.href = "../?lang=" + locale;
const menu = document.querySelector(".workbench-menu");
if (menu) {
  document.addEventListener("pointerdown", event => {
    if (menu.open && !menu.contains(event.target)) menu.open = false;
  });
  menu.addEventListener("keydown", event => {
    if (event.key !== "Escape" || !menu.open) return;
    event.preventDefault();
    menu.open = false;
    menu.querySelector("summary").focus({preventScroll: true});
  });
}

document.querySelector("[data-alvenx-home]").addEventListener("click", () => {
  if (!scrollY) return;
  scrollTo({top: 0, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth"});
});

let uploaded;
let validatingUpload;
let objectURL;
let worker;
let active = false;
let loadingRun = 0;
for (const [index, sample] of samples.entries()) {
  $("sample").add(new Option(phrase(sample.label, sample.labelZh), String(index)));
}
const currentSample = () => samples[Number($("sample").value)];
const status = (en, zh) => { $("status").textContent = phrase(en, zh); };

function clearScore() {
  $("answer").removeAttribute("aria-invalid");
  $("scored").textContent = "";
}

function clearResult() {
  $("output").textContent = "";
  $("timing").hidden = true;
  clearScore();
  $("progress").hidden = true;
  $("progress").removeAttribute("value");
}

function replaceObjectURL(blob) {
  if (objectURL) URL.revokeObjectURL(objectURL);
  objectURL = blob ? URL.createObjectURL(blob) : undefined;
}

function showFileName() {
  const name = $("file-name");
  name.textContent = uploaded?.name ?? phrase("No image selected", "未选择图片");
  name.title = uploaded?.name ?? "";
}

function showSample() {
  uploaded = undefined;
  validatingUpload = undefined;
  setBusy(active);
  showFileName();
  replaceObjectURL();
  $("upload").value = "";
  $("file-error").textContent = "";
  const sample = currentSample();
  $("preview").src = sample.image;
  $("preview").alt = phrase(sample.label, sample.labelZh);
  $("prompt").value = sample.task.prompt;
  $("prompt").lang = sample.task.metadata.language;
  $("answer").value = "";
  clearResult();
  status("Ready", "就绪");
}

function setBusy(busy) {
  active = busy;
  for (const id of ["reset-sample", "sample", "upload", "prompt", "tokens"]) $(id).disabled = busy;
  $("run").disabled = busy || Boolean(validatingUpload);
  $("cancel").disabled = !busy;
}

async function inputImage() {
  const source = uploaded ?? await fetch(currentSample().image).then(response => {
    if (!response.ok) throw new Error("Sample image unavailable");
    return response.blob();
  });
  const bitmap = await createImageBitmap(source);
  try {
    const scale = Math.min(1, 900 / Math.max(bitmap.width, bitmap.height));
    if (scale === 1) return source;
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    return await new Promise((resolve, reject) => canvas.toBlob(
      blob => blob ? resolve(blob) : reject(new Error("Image resize failed")), "image/png"
    ));
  } finally {
    bitmap.close();
  }
}

function stopWithError(reason) {
  worker?.terminate();
  worker = undefined;
  $("progress").hidden = true;
  setBusy(false);
  $("output").textContent = "";
  status("The browser model could not finish. You can retry or score a sample answer.", "浏览器模型未完成。可以重试，或对示例答案评分。");
  if (reason) console.warn("OpenMultimodalLab browser model:", reason);
}

function getWorker() {
  if (worker) return worker;
  worker = new Worker(new URL("./model.worker.js", import.meta.url), {type: "module"});
  worker.addEventListener("error", event => stopWithError(event.message));
  worker.addEventListener("message", ({data}) => {
    if (data.kind === "unsupported") {
      $("progress").hidden = true;
      setBusy(false);
      status("This browser needs WebAssembly and offscreen canvas to run the model. Sample scoring is available below.", "运行模型需要浏览器支持 WebAssembly 和离屏画布。下方仍可使用示例评分。");
    } else if (data.kind === "loading") {
      status("Loading browser model", "正在加载浏览器模型");
      $("progress").hidden = false;
    } else if (data.kind === "download") {
      $("progress").max = data.total;
      $("progress").value = data.loaded;
      const mb = Math.round(data.loaded / (1024 * 1024));
      status(`Loading model weights · ${mb} MiB`, `加载模型权重 · ${mb} MiB`);
    } else if (data.kind === "generating") {
      $("progress").hidden = true;
      status("Generating", "正在生成");
    } else if (data.kind === "token") {
      $("output").textContent += data.text;
    } else if (data.kind === "finished") {
      $("output").textContent = data.answer;
      $("elapsed").textContent = `${(data.elapsed / 1000).toFixed(2)} s`;
      $("first").textContent = Number.isFinite(data.firstToken) ? `${Math.round(data.firstToken)} ms` : "—";
      $("timing").hidden = false;
      setBusy(false);
      status("Completed in this browser", "已在此浏览器中完成");
    } else if (data.kind === "error") {
      stopWithError(data.reason);
    }
  });
  return worker;
}

async function run() {
  if (active || validatingUpload) return;
  const prompt = $("prompt").value.trim();
  if (!prompt) {
    $("prompt").focus();
    status("Enter a prompt to run.", "请输入提示词。");
    return;
  }
  clearResult();
  setBusy(true);
  const runId = ++loadingRun;
  status("Preparing image", "正在准备图片");
  try {
    const image = await inputImage();
    if (runId !== loadingRun) return;
    getWorker().postMessage({image, prompt, tokens: Number($("tokens").value)});
  } catch (error) {
    if (runId === loadingRun) stopWithError(error.message);
  }
}

$("sample").addEventListener("change", showSample);
$("upload").addEventListener("change", async () => {
  const file = $("upload").files[0];
  if (!file) return;
  if (file.size > 20 * 1024 * 1024 || !["image/png", "image/jpeg", "image/webp"].includes(file.type)) {
    validatingUpload = undefined;
    setBusy(active);
    $("upload").value = "";
    $("file-error").textContent = phrase("Choose a PNG, JPEG, or WebP image under 20 MiB.", "请选择 20 MiB 以内的 PNG、JPEG 或 WebP 图片。");
    return;
  }
  validatingUpload = file;
  setBusy(active);
  try {
    const bitmap = await createImageBitmap(file);
    bitmap.close();
  } catch {
    if (validatingUpload !== file) return;
    $("upload").value = "";
    $("file-error").textContent = phrase("The browser could not read that image.", "浏览器无法读取该图片。");
    return;
  } finally {
    if (validatingUpload === file) {
      validatingUpload = undefined;
      setBusy(active);
    }
  }
  if ($("upload").files[0] !== file) return;
  uploaded = file;
  showFileName();
  replaceObjectURL(file);
  $("preview").src = objectURL;
  $("preview").alt = file.name;
  $("file-error").textContent = "";
  clearResult();
  status("Ready", "就绪");
});
const tokenControl = $("tokens");
function updateTokens() {
  $("token-value").value = tokenControl.value;
  const ratio = (tokenControl.valueAsNumber - Number(tokenControl.min)) / (Number(tokenControl.max) - Number(tokenControl.min));
  tokenControl.style.setProperty("--range-value", `${ratio * 100}%`);
}
tokenControl.addEventListener("input", updateTokens);
updateTokens();
$("run").addEventListener("click", run);
$("prompt").addEventListener("input", () => {
  if ($("prompt").value === currentSample().task.prompt) {
    $("prompt").lang = currentSample().task.metadata.language;
  } else {
    $("prompt").removeAttribute("lang");
  }
});
$("reset-sample").addEventListener("click", () => {
  tokenControl.value = tokenControl.defaultValue;
  updateTokens();
  showSample();
});
$("cancel").addEventListener("click", () => {
  ++loadingRun;
  worker?.terminate();
  worker = undefined;
  $("progress").hidden = true;
  setBusy(false);
  status("Cancelled", "已取消");
  $("run").focus();
});
$("answer").addEventListener("input", clearScore);
$("scoring").addEventListener("submit", event => {
  event.preventDefault();
  const answer = $("answer").value.trim();
  if (!answer) {
    $("answer").setAttribute("aria-invalid", "true");
    $("scored").textContent = phrase("Enter a sample answer to score.", "请输入要评分的示例答案。");
    $("answer").focus();
    return;
  }
  const score = scoreAnswer(currentSample().task, answer);
  $("scored").textContent = phrase(`Score ${score} / 1`, `得分 ${score} / 1`);
});
showSample();
