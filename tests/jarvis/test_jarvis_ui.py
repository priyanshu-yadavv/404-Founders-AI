"""
404 FOUNDERS — Frontend Integrity & Hacker-Style JARVIS UI Verification Tests
Validates HTML structure, scoped Hacker-Style palette, JS DOM ID wiring,
and absence of fabricated metrics or synthetic enrollment bypasses.
"""

from __future__ import annotations

from pathlib import Path
import re


REPO_ROOT = Path(__file__).resolve().parent.parent.parent
HTML_PATH = REPO_ROOT / "frontend" / "public" / "index.html"
CSS_PATH = REPO_ROOT / "frontend" / "public" / "style.css"
APP_JS_PATH = REPO_ROOT / "frontend" / "public" / "app.js"


def test_jarvis_html_structure_and_scoped_hacker_theme() -> None:
    html = HTML_PATH.read_text(encoding="utf-8")
    css = CSS_PATH.read_text(encoding="utf-8")

    # Dedicated Command Center container & modals must exist
    assert 'id="view-jarvis"' in html
    assert 'class="view-panel jarvis-command-center"' in html
    assert 'id="modalVoiceEnrollment"' in html
    assert 'class="jarvis-modal-backdrop jcc-modal-theme"' in html
    assert 'id="modalJarvisPermissions"' in html

    # Sidebar must have clean valid UL structure around activity & settings
    assert '<li class="nav-item" data-view="jarvis">' in html
    assert '<li class="nav-item" data-view="activity">' in html
    assert '<li class="nav-item" data-view="settings">' in html

    # Hacker-style colors must exist inside scoped .jarvis-command-center / .jcc-* rules
    assert ".jarvis-command-center" in css
    for color in ("#080B0A", "#0D1412", "#111B17", "#39FF88", "#00D9FF", "#E8F5ED", "#82958A", "#20382C"):
        assert color.lower() in css.lower(), f"Expected scoped Hacker-Style palette color {color} in style.css"

    # Global :root Warm Neutral palette must remain preserved
    assert "--bg-main: #F4F0E8" in css


def test_jarvis_js_wired_element_ids_all_exist_in_html() -> None:
    html = HTML_PATH.read_text(encoding="utf-8")
    js = APP_JS_PATH.read_text(encoding="utf-8")

    html_ids = set(re.findall(r'id="([^"]+)"', html))

    # Extract all JARVIS section document.getElementById('...') calls
    jarvis_section = js[js.index("// JARVIS Voice Command Center Handlers"):]
    referenced_ids = set(re.findall(r"document\.getElementById\(['\"]([^'\"]+)['\"]\)", jarvis_section))

    assert len(referenced_ids) >= 35
    missing = sorted(eid for eid in referenced_ids if eid not in html_ids)
    assert not missing, f"app.js references missing HTML IDs: {missing}"


def test_jarvis_frontend_has_no_fabricated_metrics_or_synthetic_bypass() -> None:
    js = APP_JS_PATH.read_text(encoding="utf-8")

    # Must NOT have previous prototype hardcoded fake values or synthetic enrollment waveform generator
    assert "142 GB" not in js
    assert "100% (AC)" not in js
    assert "createSyntheticWavBytes" not in js

    # Must use real live endpoints & real WebAudio recording API
    assert "/api/v1/jarvis/status" in js
    assert "/api/v1/jarvis/start" in js
    assert "/api/v1/jarvis/stop" in js
    assert "/api/v1/jarvis/emergency-stop" in js
    assert "/api/v1/jarvis/tools" in js
    assert "/api/v1/jarvis/activity" in js
    assert "/api/v1/personal-ai/system/summary" in js
    assert "/ws/v1/jarvis" in js
    assert "navigator.mediaDevices.getUserMedia" in js
