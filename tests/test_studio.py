from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from openmultimodal_lab.adapters import MockAdapter
from openmultimodal_lab.models import EvaluationTask, ModelOutput
from openmultimodal_lab.runner import run_benchmark
from openmultimodal_lab.studio import (
    MAX_REPORT_ROWS,
    PLAYGROUND_MAX_NEW_TOKENS,
    PLAYGROUND_MAX_TIMEOUT_SECONDS,
    PLAYGROUND_UI_DEFAULT_NEW_TOKENS,
    PLAYGROUND_UI_DEFAULT_TIMEOUT_SECONDS,
    PLAYGROUND_UI_MIN_NEW_TOKENS,
    PLAYGROUND_UI_MIN_TIMEOUT_SECONDS,
    STUDIO_BRAND,
    PlaygroundResult,
    StudioInputError,
    StudioRuntime,
    VideoUploadInfo,
    inspect_video_upload,
    load_report_view,
    safe_studio_error,
    select_media,
)
from openmultimodal_lab.studio_assets import (
    ALVENX_MONOGRAM_PATH,
    ALVENX_MONOGRAM_SHA256,
    ALVENX_WORDMARK_SHA256,
    BRAND_HEADER_HTML,
    CLEARED_STATUS_HTML,
    EMPTY_METRICS_HTML,
    EMPTY_STATUS_HTML,
    IMAGE_UPLOAD_GUIDANCE_HTML,
    INSTRUMENT_SANS_REVISION,
    INSTRUMENT_SANS_SHA256,
    MISANS_PATH,
    OVERVIEW_HTML,
    STUDIO_CSS,
    STUDIO_NAV_JS,
    VIDEO_UPLOAD_GUIDANCE_HTML,
    WORKSPACE_GUIDE_HTML,
    WORKSPACE_INPUT_HEADER_HTML,
    WORKSPACE_OUTPUT_HEADER_HTML,
    render_playground_metrics,
    render_success_status,
    render_video_upload_info,
)
from openmultimodal_lab.studio_ui import (
    DEFAULT_PROMPT,
    _clear_workspace,
    _default_prompt_if_empty,
    _inspect_video_upload,
    _open_report,
    _run_playground,
    build_app,
    launch_studio,
)


class RecordingAdapter:
    name = "recording"
    revision = "revision-1"

    def __init__(self, *, media_root: Path, max_new_tokens: int) -> None:
        self.media_root = media_root
        self.max_new_tokens = max_new_tokens
        self.calls: list[tuple[EvaluationTask, float | None]] = []

    def generate(
        self,
        task: EvaluationTask,
        *,
        timeout_seconds: float | None = None,
    ) -> ModelOutput:
        self.calls.append((task, timeout_seconds))
        return ModelOutput(
            text="A blue circle.",
            backend=self.name,
            model_revision=self.revision,
            usage={
                "ttft_ms": 12.5,
                "output_tokens_per_second": 20.0,
                "peak_gpu_memory_mb": 512.0,
            },
        )


@unittest.skipUnless(importlib.util.find_spec("playwright"), "Playwright is optional")
class StudioHomeBrowserTests(unittest.TestCase):
    def test_home_preserves_url_and_workspace_for_pointer_keyboard_and_reduced_motion(self) -> None:
        from playwright.sync_api import sync_playwright

        # Exercise the shipped header, styles, and binding with the DOM contract
        # used by Gradio; no inference backend or model download is needed.
        document = (
            '<!doctype html><html><head><meta charset="utf-8"><style>' + STUDIO_CSS + '</style></head>'
            '<body><form class="gradio-container" style="height:3000px">'
            '<div id="studio-brand-header">' + BRAND_HEADER_HTML + '</div>'
            '<div id="studio-tabs"><div class="tab-wrapper">'
            '<button type="button" role="tab" data-tab-id="run" aria-selected="false">Run</button>'
            '<button type="button" role="tab" data-tab-id="reports" aria-selected="true">Reports</button>'
            '</div></div><textarea id="saved-input">Keep this prompt</textarea>'
            '<output id="saved-result">Keep this result</output></form>'
            '<script>' + STUDIO_NAV_JS + '</script></body></html>'
        )
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.route("http://oml.test/**", lambda route: route.fulfill(body=document, content_type="text/html"))
                page.goto("http://oml.test/?source=local#reports")
                home = page.get_by_role("button", name="AlvenX — Back to top")
                page.wait_for_function("() => document.querySelector('[data-alvenx-home]').onclick !== null")
                page.evaluate("""() => {
                    window.__homeDocument = 'retained';
                    window.__homeSubmits = 0;
                    document.querySelector('form').addEventListener('submit', event => {
                        event.preventDefault(); window.__homeSubmits++;
                    });
                    window.__homeCalls = [];
                    const scroll = window.scrollTo.bind(window);
                    window.scrollTo = options => { window.__homeCalls.push(options); scroll(options); };
                }""")
                state = """() => ({url: location.href, history: history.length,
                    input: document.querySelector('#saved-input').value,
                    output: document.querySelector('#saved-result').textContent,
                    view: document.querySelector('[aria-selected="true"]').dataset.tabId,
                    document: window.__homeDocument, submits: window.__homeSubmits})"""
                before = page.evaluate(state)
                for reduced in ("no-preference", "reduce"):
                    page.emulate_media(reduced_motion=reduced)
                    for activation in ("click", "Enter", "Space"):
                        page.evaluate("window.scrollTo({top:0,behavior:'instant'}); window.__homeCalls=[]")
                        if activation == "click":
                            home.click()
                        else:
                            home.evaluate("element => element.focus({preventScroll:true})")
                            home.press(activation)
                        self.assertEqual(page.evaluate("window.scrollY"), 0)
                        self.assertEqual(page.evaluate("window.__homeCalls"), [])
                        page.evaluate("window.scrollTo({top:1800,behavior:'instant'}); window.__homeCalls=[]")
                        self.assertGreater(page.evaluate("window.scrollY"), 0)
                        if activation == "click":
                            home.click()
                        else:
                            home.evaluate("element => element.focus({preventScroll:true})")
                            home.press(activation)
                        page.wait_for_function("() => window.scrollY === 0")
                        self.assertEqual(page.evaluate("window.__homeCalls"), [{
                            "top": 0, "left": 0,
                            "behavior": "instant" if reduced == "reduce" else "smooth",
                        }])
                        self.assertEqual(page.evaluate(state), before)
                self.assertEqual(home.evaluate("element => getComputedStyle(element).width"), "160px")
                self.assertEqual(home.evaluate("element => getComputedStyle(element).outlineStyle"), "solid")
                page.set_viewport_size({"width": 320, "height": 800})
                selector = page.get_by_role("combobox", name="Studio view")
                self.assertTrue(selector.is_visible())
                self.assertEqual(selector.input_value(), "reports")
                self.assertLessEqual(selector.evaluate("el => el.getBoundingClientRect().right"), 320)
                page.locator("[data-tab-id=run]").evaluate(
                    "tab => tab.addEventListener('click', () => { window.chosenView = tab.dataset.tabId; })"
                )
                selector.select_option("run")
                self.assertEqual(page.evaluate("window.chosenView"), "run")
            finally:
                browser.close()


class StudioRuntimeTests(unittest.TestCase):
    def _media(self, root: Path, name: str = "sample.png") -> Path:
        path = root / name
        path.write_bytes(b"not-decoded-by-test")
        return path

    def test_select_media_requires_exactly_one_supported_nonempty_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            image = self._media(root)
            video = self._media(root, "sample.mp4")
            unsupported = self._media(root, "sample.exe")

            self.assertEqual(select_media(image, None), (image.resolve(), "image"))
            with self.assertRaisesRegex(StudioInputError, "upload one"):
                select_media(None, None)
            with self.assertRaisesRegex(StudioInputError, "either"):
                select_media(image, video)
            with self.assertRaisesRegex(StudioInputError, "unsupported image"):
                select_media(unsupported, None)

    def test_runtime_reuses_one_backend_and_preserves_unscored_boundary(self) -> None:
        created: list[RecordingAdapter] = []

        def factory(
            backend: str,
            *,
            media_root: Path,
            max_new_tokens: int,
        ) -> RecordingAdapter:
            del backend
            adapter = RecordingAdapter(
                media_root=media_root,
                max_new_tokens=max_new_tokens,
            )
            created.append(adapter)
            return adapter

        runtime = StudioRuntime(adapter_factory=factory)
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            first = self._media(root, "first.png")
            second_root = root / "second"
            second_root.mkdir()
            second = self._media(second_root, "second.jpg")

            result = runtime.run_playground(
                backend="mock",
                prompt="  Describe it.  ",
                image_path=first,
                video_path=None,
                max_new_tokens=32,
                timeout_seconds=60,
            )
            runtime.run_playground(
                backend="mock",
                prompt="Read it.",
                image_path=second,
                video_path=None,
                max_new_tokens=48,
                timeout_seconds=90,
            )

        self.assertEqual(len(created), 1)
        self.assertEqual(result.response_text, "A blue circle.")
        self.assertEqual(result.usage["ttft_ms"], 12.5)
        self.assertEqual(created[0].max_new_tokens, 48)
        self.assertEqual(created[0].media_root, second.parent.resolve())
        task, timeout = created[0].calls[0]
        self.assertEqual(task.prompt, "Describe it.")
        self.assertEqual(task.metadata["category"], "unscored-playground")
        self.assertEqual(task.expected_keywords, ())
        self.assertEqual(timeout, 60.0)

    def test_runtime_switches_backend_and_validates_parameters(self) -> None:
        backends: list[str] = []

        def factory(backend: str, **kwargs: object) -> RecordingAdapter:
            backends.append(backend)
            return RecordingAdapter(
                media_root=kwargs["media_root"],
                max_new_tokens=kwargs["max_new_tokens"],
            )

        runtime = StudioRuntime(adapter_factory=factory)
        with tempfile.TemporaryDirectory() as temp_dir:
            media = self._media(Path(temp_dir))
            for backend in ("mock", "qwen3-vl"):
                runtime.run_playground(
                    backend=backend,
                    prompt="Describe.",
                    image_path=media,
                    video_path=None,
                    max_new_tokens=16,
                    timeout_seconds=30,
                )
            with self.assertRaisesRegex(StudioInputError, "prompt cannot be empty"):
                runtime.run_playground(
                    backend="mock",
                    prompt=" ",
                    image_path=media,
                    video_path=None,
                    max_new_tokens=16,
                    timeout_seconds=30,
                )
            with self.assertRaisesRegex(StudioInputError, "unsupported backend"):
                runtime.run_playground(
                    backend="unknown",
                    prompt="Describe.",
                    image_path=media,
                    video_path=None,
                    max_new_tokens=16,
                    timeout_seconds=30,
                )
            with self.assertRaisesRegex(StudioInputError, "max new tokens"):
                runtime.run_playground(
                    backend="mock",
                    prompt="Describe.",
                    image_path=media,
                    video_path=None,
                    max_new_tokens=PLAYGROUND_MAX_NEW_TOKENS + 1,
                    timeout_seconds=30,
                )
            with self.assertRaisesRegex(StudioInputError, "timeout"):
                runtime.run_playground(
                    backend="mock",
                    prompt="Describe.",
                    image_path=media,
                    video_path=None,
                    max_new_tokens=16,
                    timeout_seconds=PLAYGROUND_MAX_TIMEOUT_SECONDS + 1,
                )

        self.assertEqual(backends, ["mock", "qwen3-vl"])

    def test_report_view_is_read_only_and_bounded(self) -> None:
        task = EvaluationTask(
            id="task-1",
            prompt="Describe.",
            expected_keywords=("blue",),
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "run.jsonl"
            run_benchmark([task], MockAdapter(), source)
            before = source.read_bytes()
            view = load_report_view(source)
            after = source.read_bytes()

            self.assertEqual(view.filename, "run.jsonl")
            self.assertEqual(len(view.rows), 1)
            self.assertEqual(view.rows[0][2], "task-1")
            self.assertEqual(before, after)

            with patch(
                "openmultimodal_lab.studio.MAX_REPORT_ROWS",
                0,
            ), self.assertRaisesRegex(StudioInputError, "more than"):
                load_report_view(source)

            wrong_type = Path(temp_dir) / "run.txt"
            wrong_type.write_bytes(before)
            with self.assertRaisesRegex(StudioInputError, "must be a .jsonl"):
                load_report_view(wrong_type)

        self.assertEqual(MAX_REPORT_ROWS, 2_000)

    def test_ui_wrappers_return_safe_errors(self) -> None:
        response, metrics, status = _run_playground(
            StudioRuntime(),
            "mock",
            "C:" + "\\Users\\Albert\\missing.png",
            None,
            "Describe.",
            32,
            60,
        )
        self.assertEqual(response, "")
        self.assertIn("LIVE TELEMETRY", metrics)
        self.assertNotIn("Albert", status)

        summary, text, rows = _open_report(None)
        self.assertIn("Select a JSONL", summary)
        self.assertEqual(text, "")
        self.assertEqual(rows, [])

    def test_clear_workspace_removes_hidden_media_prompt_and_output(self) -> None:
        cleared = _clear_workspace()

        self.assertEqual(cleared[:4], (None, None, "", ""))
        self.assertEqual(cleared[4], EMPTY_METRICS_HTML)
        self.assertEqual(cleared[5], CLEARED_STATUS_HTML)
        self.assertEqual(cleared[6], VIDEO_UPLOAD_GUIDANCE_HTML)
        self.assertIn("remains warm", cleared[5])

    def test_empty_ui_prompt_falls_back_to_the_visible_default(self) -> None:
        self.assertEqual(_default_prompt_if_empty(""), DEFAULT_PROMPT)
        self.assertEqual(_default_prompt_if_empty("   "), DEFAULT_PROMPT)
        self.assertEqual(
            _default_prompt_if_empty("What color is the car?"),
            "What color is the car?",
        )

    def test_ui_playground_wrapper_completes_with_mock_backend(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            media = self._media(Path(temp_dir))
            response, metrics, status = _run_playground(
                StudioRuntime(),
                "mock",
                str(media),
                None,
                "   ",
                32,
                60,
            )

        self.assertTrue(response)
        self.assertIn("Unscored", metrics)
        self.assertIn("Completed locally", status)

    def test_brand_assets_are_local_and_wordmark_has_accessible_home_control(self) -> None:
        combined = BRAND_HEADER_HTML + STUDIO_CSS
        self.assertIn(STUDIO_BRAND, combined)
        self.assertIn("data:image/svg+xml;base64,", BRAND_HEADER_HTML)
        self.assertIn('class="brand-wordmark-image"', BRAND_HEADER_HTML)
        self.assertIn("width: 160px", STUDIO_CSS)
        self.assertIn('data-alvenx-home aria-label="AlvenX — Back to top"', BRAND_HEADER_HTML)
        self.assertNotIn("<svg", BRAND_HEADER_HTML.casefold())
        self.assertIn('data-studio-tab="run"', BRAND_HEADER_HTML)
        self.assertIn('data-studio-tab="reports"', BRAND_HEADER_HTML)
        self.assertIn('data-studio-tab="method"', BRAND_HEADER_HTML)
        self.assertIn("Studio v1.1.2 · Evidence v1.0.0", BRAND_HEADER_HTML)
        self.assertIn("Evidence v1.0.0", BRAND_HEADER_HTML)
        self.assertIn('document.title = "OpenMultimodalLab · AlvenX"', STUDIO_NAV_JS)
        self.assertIn("top: 14px", STUDIO_CSS)
        self.assertGreaterEqual(STUDIO_CSS.count("z-index: 100"), 2)
        header_nav_css = STUDIO_CSS.split(".header-nav {", 1)[1].split("}", 1)[0]
        header_nav_button_css = STUDIO_CSS.split(".header-nav button {", 1)[1].split(
            "}", 1
        )[0]
        self.assertIn("padding: 0;", header_nav_css)
        self.assertIn("margin: 0 !important;", header_nav_button_css)
        self.assertIn(
            "width: calc(min(100%, 1480px) - 2 * clamp(18px, 5vw, 74px))",
            STUDIO_CSS,
        )
        self.assertNotIn("developer-signal", combined)
        self.assertNotIn("addEventListener", combined)
        self.assertNotIn("http://", combined)
        self.assertNotIn("https://", combined)

    def test_studio_uses_an_explicit_light_surface_palette(self) -> None:
        self.assertIn("--alx-panel: rgb(255 255 255 / 72%)", STUDIO_CSS)
        self.assertIn("--alx-ink: #0b1731", STUDIO_CSS)
        self.assertIn("--alx-reading: #334155", STUDIO_CSS)
        self.assertIn("--alx-muted: #52647a", STUDIO_CSS)
        self.assertIn("color-scheme: light", STUDIO_CSS)
        self.assertIn(
            "radial-gradient(circle at 12% 5%, rgb(147 197 253 / 42%), transparent 34%)",
            STUDIO_CSS,
        )
        self.assertIn(
            "radial-gradient(circle at 84% 7%, rgb(167 139 250 / 28%), transparent 36%)",
            STUDIO_CSS,
        )
        for fragment in (
            ".media-guidance.warning { border-color: rgb(79 70 229 / 28%); background: rgb(79 70 229 / 8%); }",
            ".media-guidance.compatible { border-color: rgb(37 99 235 / 20%); background: rgb(147 197 253 / 28%); }",
            ".run-status.warning { border-color: rgb(79 70 229 / 28%); background: rgb(79 70 229 / 8%); color: var(--alx-indigo); }",
            ".run-status.warning > span { background: var(--alx-indigo); }",
            ".run-status.error { border-color: rgb(124 58 237 / 42%); background: rgb(237 233 254 / 62%); color: #6d28d9; }",
            ".run-status.error > span { background: var(--alx-violet); }",
            ".status-pill.complete { background: rgb(147 197 253 / 28%); color: var(--alx-blue); }",
            ".protocol-pill.formal { background: rgb(147 197 253 / 28%); color: var(--alx-blue); }",
        ):
            self.assertIn(fragment, STUDIO_CSS)

    def test_studio_uses_one_locked_brand_type_system(self) -> None:
        self.assertIn('font-family: "Instrument Sans"', STUDIO_CSS)
        self.assertIn('--alx-font: "Instrument Sans"', STUDIO_CSS)
        self.assertIn(
            '--alx-mono: "Cascadia Code", "SFMono-Regular", Menlo, Consolas, '
            '"Liberation Mono", "MiSans", monospace;',
            STUDIO_CSS,
        )
        for selector in ("code", "pre", "kbd", "samp", ".cm-scroller", ".cm-content", ".cm-line"):
            self.assertIn(f".gradio-container {selector}", STUDIO_CSS)
        self.assertIn('font-feature-settings: "ss01" 1, "ss02" 1', STUDIO_CSS)
        self.assertNotIn('class="brand-ai"', BRAND_HEADER_HTML)
        self.assertIn("text-transform: uppercase", STUDIO_CSS)
        self.assertIn(
            "linear-gradient(145deg, #fbfdff 0%, #f1f7ff 49%, #e7f1ff 100%)",
            STUDIO_CSS,
        )
        self.assertIn(
            "var(--alx-blue), var(--alx-indigo) 52%, var(--alx-violet)",
            STUDIO_CSS,
        )
        self.assertNotIn("#0f766e", STUDIO_CSS)
        self.assertNotIn("--alx-teal", STUDIO_CSS)
        self.assertNotIn(
            "font-family: Arial, Helvetica, ui-sans-serif, sans-serif",
            STUDIO_CSS,
        )

    def test_studio_uses_the_locked_static_interface_standard(self) -> None:
        self.assertIn("--alx-glass: rgb(255 255 255 / 28%)", STUDIO_CSS)
        self.assertIn("--alx-glass-hover: rgb(255 255 255 / 35%)", STUDIO_CSS)
        self.assertIn("--alx-glass-edge: rgb(255 255 255 / 68%)", STUDIO_CSS)
        self.assertIn("--alx-highlight: rgb(255 255 255 / 72%)", STUDIO_CSS)
        self.assertIn("background-attachment: fixed", STUDIO_CSS)
        self.assertNotIn("@keyframes", STUDIO_CSS)
        self.assertIn('[role="tab"]:focus-visible', STUDIO_CSS)
        self.assertIn("outline: 3px solid rgb(37 99 235 / 42%)", STUDIO_CSS)
        self.assertIn("#studio-run-button", STUDIO_CSS)
        self.assertIn("background-color: var(--alx-glass)", STUDIO_CSS)
        self.assertIn("background-color: var(--alx-glass-hover)", STUDIO_CSS)
        self.assertIn("border-color: rgb(255 255 255 / 84%)", STUDIO_CSS)
        self.assertIn("inset 0 1px 0 rgb(255 255 255 / 80%)", STUDIO_CSS)
        self.assertIn("@media (prefers-reduced-motion: reduce)", STUDIO_CSS)
        self.assertNotIn("button.primary:hover { filter: brightness", STUDIO_CSS)

    def test_vendored_brand_font_is_integrity_and_license_bound(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        font_root = project_root / "src/openmultimodal_lab/assets/fonts"
        encoded = "".join(
            (font_root / "InstrumentSans-wdth-wght.woff2.b64")
            .read_text(encoding="ascii")
            .split()
        )
        payload = base64.b64decode(encoded, validate=True)
        license_text = (font_root / "InstrumentSans-OFL.txt").read_text(
            encoding="utf-8"
        )

        self.assertEqual(payload[:4], b"wOF2")
        self.assertEqual(hashlib.sha256(payload).hexdigest(), INSTRUMENT_SANS_SHA256)
        self.assertEqual(
            INSTRUMENT_SANS_REVISION,
            "7fa22308a3d0c94ee2b3cd537a1196b65db34a3e",
        )
        self.assertIn("SIL OPEN FONT LICENSE Version 1.1", license_text)

    def test_misans_package_retains_original_shards_css_and_license(self) -> None:
        manifest = json.loads((MISANS_PATH / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["font_family"], "MiSans")
        self.assertEqual(manifest["css_weights"], [400, 500, 600, 700])
        self.assertEqual(len(manifest["files"]), 228)
        self.assertEqual(
            sorted(path.name for path in MISANS_PATH.glob("*.woff2")),
            sorted(entry["file"] for entry in manifest["files"]),
        )
        for entry in [manifest["local_css"], manifest["license"], *manifest["files"]]:
            payload = (MISANS_PATH / entry["file"]).read_bytes()
            self.assertEqual(len(payload), entry["bytes"])
            self.assertEqual(hashlib.sha256(payload).hexdigest(), entry["sha256"])
        self.assertIn('"Instrument Sans", "MiSans"', STUDIO_CSS)
        self.assertIn("var(--alx-mono)", STUDIO_CSS)

    def test_packaged_header_wordmark_uses_canonical_font_outlines(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        packaged = (
            project_root
            / "src/openmultimodal_lab/assets/brand/alvenx-wordmark.svg.b64"
        )
        packaged_bytes = base64.b64decode(
            "".join(packaged.read_text(encoding="ascii").split()),
            validate=True,
        )
        wordmark = packaged_bytes.decode("utf-8")

        self.assertNotIn(b"\r", packaged_bytes)
        self.assertEqual(
            hashlib.sha256(packaged_bytes).hexdigest(),
            ALVENX_WORDMARK_SHA256,
        )
        self.assertIn('viewBox="0 0 330 100"', wordmark)
        self.assertIn("<title id=\"title\">AlvenX</title>", wordmark)
        self.assertNotIn("Multimodal Evidence", wordmark)
        self.assertNotIn('class="signal"', wordmark)
        self.assertIn("Instrument Sans outlines", wordmark)
        self.assertGreaterEqual(wordmark.count('class="accent"'), 1)
        self.assertIn('id="brand-gradient"', wordmark)
        self.assertIn('gradientUnits="userSpaceOnUse"', wordmark)
        self.assertIn('x1="0" y1="720" x2="1050" y2="0"', wordmark)
        self.assertIn('stop-color="#2563eb"', wordmark)
        self.assertIn('offset="50%" stop-color="#2563eb"', wordmark)
        self.assertIn('offset="64%" stop-color="#4f46e5"', wordmark)
        self.assertIn('stop-color="#4f46e5"', wordmark)
        self.assertIn('stop-color="#7c3aed"', wordmark)
        self.assertIn('id="brand-l"', wordmark)
        self.assertIn('id="brand-Al"', wordmark)
        self.assertIn('href="#brand-Al"', wordmark)
        self.assertIn('href="#brand-v" x="817.227"', wordmark)
        self.assertIn('transform="translate(24.004 82)', wordmark)
        self.assertIn('id="brand-nX-ligature"', wordmark)
        self.assertIn(
            'href="#brand-X" transform="translate(2207.949 0) scale(.877778)"',
            wordmark,
        )
        self.assertNotIn("teal", wordmark.casefold())
        self.assertGreaterEqual(wordmark.count("<path"), 7)
        self.assertNotIn("<text", wordmark)
        self.assertNotIn("font-family", wordmark)

    def test_packaged_favicon_is_the_canonical_square_ax_monogram(self) -> None:
        payload = ALVENX_MONOGRAM_PATH.read_bytes()
        monogram = payload.decode("utf-8")

        self.assertEqual(
            hashlib.sha256(payload).hexdigest(), ALVENX_MONOGRAM_SHA256
        )
        self.assertIn(
            'width="1000" height="1000" viewBox="0 0 1000 1000"', monogram
        )
        self.assertIn("AlvenX AX monogram", monogram)
        self.assertNotIn("AlvenX.com", monogram)

    def test_media_guidance_documents_bounded_aspect_safe_inputs(self) -> None:
        self.assertIn("25 MiB", IMAGE_UPLOAD_GUIDANCE_HTML)
        self.assertIn("full frame preserved", IMAGE_UPLOAD_GUIDANCE_HTML)
        self.assertIn("50 MiB", VIDEO_UPLOAD_GUIDANCE_HTML)
        self.assertIn("60 seconds", VIDEO_UPLOAD_GUIDANCE_HTML)
        self.assertIn("H.264", VIDEO_UPLOAD_GUIDANCE_HTML)
        self.assertIn("object-fit: contain", STUDIO_CSS)
        self.assertIn("max-height: 320px", STUDIO_CSS)

    def test_workspace_is_function_first_and_visually_grouped(self) -> None:
        workspace = (
            WORKSPACE_INPUT_HEADER_HTML
            + WORKSPACE_OUTPUT_HEADER_HTML
            + STUDIO_CSS
        )

        self.assertIn("RUN CONFIGURATION", workspace)
        self.assertIn("EVIDENCE CONSOLE", workspace)
        self.assertIn("Cold load once · warm reuse", workspace)
        self.assertIn(".studio-workspace", STUDIO_CSS)
        self.assertIn(".workspace-panel", STUDIO_CSS)
        self.assertIn("Turn one source into inspectable evidence", WORKSPACE_GUIDE_HTML)
        self.assertIn("Inputs stay in the local Studio process", WORKSPACE_GUIDE_HTML)
        self.assertIn("Measure multimodal models", OVERVIEW_HTML)
        self.assertIn("Unscored preview", WORKSPACE_OUTPUT_HEADER_HTML)
        self.assertIn("<ol>", WORKSPACE_GUIDE_HTML)
        self.assertIn(".run-map", STUDIO_CSS)
        self.assertIn("#media-tabs", STUDIO_CSS)
        self.assertIn("#alvenx-header", STUDIO_CSS)
        self.assertIn("border-radius: 26px", STUDIO_CSS)
        self.assertIn("background: rgb(255 255 255 / 26%)", STUDIO_CSS)
        self.assertIn("interface revision 2026-08-30.1", STUDIO_CSS)
        self.assertIn("line-height: 1.55 !important", STUDIO_CSS)
        self.assertIn('#media-tabs .visually-hidden button', STUDIO_CSS)
        self.assertIn("html, body { min-width: 0", STUDIO_CSS)
        self.assertIn("@media (max-width: 1099px)", STUDIO_CSS)
        self.assertIn("flex-direction: column !important", STUDIO_CSS)
        self.assertIn("summary:focus-visible", STUDIO_CSS)
        self.assertIn(".generation-controls > .label-wrap", STUDIO_CSS)
        self.assertNotIn("min-width: 1080px", STUDIO_CSS)

        ui_source = (
            Path(__file__).resolve().parents[1]
            / "src/openmultimodal_lab/studio_ui.py"
        ).read_text(encoding="utf-8")
        self.assertIn('"Generation controls",\n                            open=False,', ui_source)

    def test_playground_result_hierarchy_is_explicitly_unscored(self) -> None:
        result = PlaygroundResult(
            response_text="done",
            latency_ms=100.0,
            model_revision="revision-1",
            backend="qwen3-vl",
            media_kind="image",
            usage={
                "ttft_ms": 12.5,
                "output_tokens_per_second": 20.0,
                "peak_gpu_memory_mb": 512.0,
            },
        )

        metrics = render_playground_metrics(result)

        for label in ("Score", "Latency", "TTFT", "Peak VRAM"):
            self.assertIn(f"<span>{label}</span>", metrics)
        self.assertIn("Unscored", metrics)
        self.assertIn("COMPLETED", metrics)
        self.assertIn("Output rate", metrics)
        self.assertIn("READY", EMPTY_METRICS_HTML)

    def test_studio_viewport_evidence_matches_the_closure_contract(self) -> None:
        evidence_root = (
            Path(__file__).resolve().parents[1] / "docs/assets/studio"
        )
        audit = json.loads(
            (evidence_root / "viewport-audit.json").read_text(encoding="utf-8")
        )

        self.assertEqual(
            [item["width_px"] for item in audit["viewports"]],
            [900, 1024, 1280, 1440, 1600],
        )
        self.assertEqual(audit["tabs_checked"], ["Run", "Reports", "Method"])
        self.assertTrue(audit["all_tabs_no_horizontal_overflow"])
        self.assertTrue(
            all(not item["horizontal_overflow"] for item in audit["viewports"])
        )
        self.assertTrue(
            all(
                item["minimum_critical_target_height_px"] >= 44
                for item in audit["viewports"]
            )
        )
        self.assertEqual(
            [item["workspace_direction"] for item in audit["viewports"]],
            ["column", "column", "row", "row", "row"],
        )
        self.assertEqual(audit["score_without_protocol"], "Unscored")
        self.assertEqual(
            audit["keyboard"]["generation_controls"]["display_after_enter"],
            "block",
        )

        for item in audit["viewports"]:
            payload = (evidence_root / item["screenshot"]).read_bytes()
            self.assertEqual(hashlib.sha256(payload).hexdigest(), item["screenshot_sha256"])
            self.assertEqual(payload[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">I", payload[16:20])[0], item["width_px"])
            self.assertEqual(
                struct.unpack(">I", payload[20:24])[0],
                item["screenshot_height_px"],
            )

    def test_run_status_explains_cold_and_warm_model_reuse(self) -> None:
        self.assertIn("Ready for a cold run", EMPTY_STATUS_HTML)
        self.assertIn("remains warm", EMPTY_STATUS_HTML)
        result = PlaygroundResult(
            response_text="done",
            latency_ms=100.0,
            model_revision="revision-1",
            backend="qwen3-vl",
            media_kind="image",
            usage={"output_tokens": 12, "max_new_tokens": 64},
        )

        self.assertIn("Model warm", render_success_status(result))

    def test_hevc_notice_explains_browser_model_compatibility_split(self) -> None:
        info = VideoUploadInfo(
            codec="hevc",
            width=1280,
            height=720,
            duration_seconds=8.9,
            frame_count=267,
            fps=30.0,
            size_bytes=3_266_915,
        )

        notice = render_video_upload_info(info)

        self.assertIn("HEVC/H.265 · model-readable", notice)
        self.assertIn("play only the audio", notice)
        self.assertIn("Local model analysis still uses PyAV", notice)
        self.assertIn("1280×720", notice)
        with patch(
            "openmultimodal_lab.studio_ui.inspect_video_upload",
            return_value=info,
        ):
            self.assertEqual(_inspect_video_upload("video.mp4"), notice)
        self.assertEqual(_inspect_video_upload(None), VIDEO_UPLOAD_GUIDANCE_HTML)

    @unittest.skipUnless(
        importlib.util.find_spec("av") is not None,
        "PyAV is an optional real-model dependency",
    )
    def test_video_upload_inspection_reads_path_free_metadata(self) -> None:
        source = (
            Path(__file__).resolve().parents[1]
            / "examples"
            / "assets"
            / "synthetic-video-v1"
            / "count-increase.avi"
        )

        info = inspect_video_upload(source)

        self.assertEqual(info.width, 160)
        self.assertEqual(info.height, 120)
        self.assertGreater(info.size_bytes, 0)
        self.assertNotIn(str(source), repr(info))

    def test_token_limit_is_visible_when_response_may_be_truncated(self) -> None:
        self.assertEqual(PLAYGROUND_UI_DEFAULT_NEW_TOKENS, 512)
        self.assertEqual(PLAYGROUND_MAX_NEW_TOKENS, 1_024)
        self.assertGreater(
            PLAYGROUND_MAX_NEW_TOKENS,
            PLAYGROUND_UI_DEFAULT_NEW_TOKENS,
        )

        result = PlaygroundResult(
            response_text="An incomplete sentence",
            backend="qwen3-vl",
            model_revision="revision-1",
            latency_ms=100.0,
            usage={"output_tokens": 64, "max_new_tokens": 64},
            media_kind="video",
        )

        status = render_success_status(result)
        metrics = render_playground_metrics(result)

        self.assertIn("may be truncated", status)
        self.assertIn("Increase Max new tokens", status)
        self.assertIn("64 / 64 tokens", metrics)

        maxed_result = PlaygroundResult(
            response_text="Still incomplete",
            backend="qwen3-vl",
            model_revision="revision-1",
            latency_ms=100.0,
            usage={
                "output_tokens": PLAYGROUND_MAX_NEW_TOKENS,
                "max_new_tokens": PLAYGROUND_MAX_NEW_TOKENS,
            },
            media_kind="video",
        )
        self.assertIn("split the prompt", render_success_status(maxed_result))

    def test_safe_error_redacts_absolute_paths(self) -> None:
        local_path = "C:" + "\\Users\\Albert\\secret.png"
        result = safe_studio_error(ValueError(local_path))
        self.assertNotIn("Albert", result)
        self.assertIn("<local-path>", result)


@unittest.skipUnless(
    importlib.util.find_spec("gradio") is not None,
    "optional Gradio dependency is not installed",
)
class StudioGradioTests(unittest.TestCase):
    @unittest.skipIf(
        sys.platform == "win32",
        "Gradio 6.22 leaves build-only event-loop resources on Windows",
    )
    def test_app_builds_with_private_event_endpoints(self) -> None:
        app = build_app()
        try:
            dependencies = app.config["dependencies"]
            self.assertEqual(len(dependencies), 5)
            self.assertTrue(
                all(
                    item["api_visibility"] == "private"
                    for item in dependencies
                )
            )
            self.assertFalse(app.config["analytics_enabled"])
            tab_labels = [
                item["props"].get("label")
                for item in app.config["components"]
                if item.get("type") == "tabitem"
                and item["props"].get("id") in {"run", "reports", "method"}
            ]
            self.assertEqual(
                tab_labels[:3],
                ["Run", "Reports", "Method"],
            )
            clear_button = next(
                item
                for item in app.config["components"]
                if item.get("type") == "button"
                and item["props"].get("value") == "Clear"
            )
            prompt_component = next(
                item
                for item in app.config["components"]
                if item.get("type") == "textbox"
                and item["props"].get("label") == "Prompt"
            )
            clear_event = next(
                item
                for item in dependencies
                if (clear_button["id"], "click") in item["targets"]
            )
            self.assertEqual(len(clear_event["outputs"]), 7)
            self.assertIn(prompt_component["id"], clear_event["outputs"])
            run_button = next(
                item
                for item in app.config["components"]
                if item.get("type") == "button"
                and item["props"].get("value") == "Run locally"
            )
            backend_component = next(
                item
                for item in app.config["components"]
                if item.get("type") == "dropdown"
                and item["props"].get("label") == "Local backend"
            )
            component_order = {
                item["id"]: index
                for index, item in enumerate(app.config["components"])
            }
            self.assertLess(
                component_order[backend_component["id"]],
                component_order[run_button["id"]],
            )
            self.assertLess(
                component_order[backend_component["id"]],
                component_order[clear_button["id"]],
            )
            prompt_prepare_event = next(
                item
                for item in dependencies
                if (run_button["id"], "click") in item["targets"]
            )
            self.assertEqual(
                prompt_prepare_event["outputs"],
                [prompt_component["id"]],
            )
            image_components = [
                item
                for item in app.config["components"]
                if item["props"].get("label")
                == "Image or document screenshot"
            ]
            self.assertEqual(len(image_components), 1)
            self.assertIsNone(image_components[0]["props"].get("format"))
            self.assertIsNone(image_components[0]["props"].get("height"))
            video_components = [
                item
                for item in app.config["components"]
                if item.get("type") == "video"
                and item["props"].get("label") == "Short video"
            ]
            self.assertEqual(len(video_components), 1)
            self.assertTrue(video_components[0]["props"].get("include_audio"))
            self.assertIsNone(video_components[0]["props"].get("height"))
            sliders = {
                item["props"].get("label"): item["props"]
                for item in app.config["components"]
                if item.get("type") == "slider"
            }
            self.assertEqual(
                sliders["Max new tokens"]["minimum"],
                PLAYGROUND_UI_MIN_NEW_TOKENS,
            )
            self.assertEqual(
                sliders["Max new tokens"]["value"],
                PLAYGROUND_UI_DEFAULT_NEW_TOKENS,
            )
            self.assertEqual(
                sliders["Timeout (seconds)"]["minimum"],
                PLAYGROUND_UI_MIN_TIMEOUT_SECONDS,
            )
            self.assertEqual(
                sliders["Timeout (seconds)"]["value"],
                PLAYGROUND_UI_DEFAULT_TIMEOUT_SECONDS,
            )
        finally:
            app.close(verbose=False)

    def test_launch_forces_local_security_controls(self) -> None:
        class FakeApp:
            def __init__(self) -> None:
                self.kwargs: dict[str, object] = {}

            def launch(self, **kwargs: object) -> str:
                self.kwargs = kwargs
                return "launched"

        fake = FakeApp()
        with patch(
            "openmultimodal_lab.studio_ui.build_app",
            return_value=fake,
        ):
            result = launch_studio(
                host="127.0.0.1",
                port=8765,
                inbrowser=False,
            )
        self.assertEqual(result, "launched")
        self.assertEqual(fake.kwargs["server_name"], "127.0.0.1")
        self.assertFalse(fake.kwargs["share"])
        self.assertEqual(fake.kwargs["allowed_paths"], [str(MISANS_PATH)])
        self.assertIn("/gradio_api/file=", fake.kwargs["head"])
        self.assertTrue(fake.kwargs["head"].endswith('/misans.css">'))
        self.assertFalse(fake.kwargs["enable_monitoring"])
        self.assertTrue(fake.kwargs["strict_cors"])
        self.assertEqual(fake.kwargs["js"], STUDIO_NAV_JS)
        self.assertEqual(fake.kwargs["favicon_path"], ALVENX_MONOGRAM_PATH)

        with self.assertRaisesRegex(ValueError, "loopback"):
            launch_studio(host="0.0.0.0")
        with self.assertRaisesRegex(ValueError, "port"):
            launch_studio(port=0)
