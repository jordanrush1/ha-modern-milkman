"""Structural validation tests for HACS metadata, HA integration, card, MCP, and workflows."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import py_compile
import re
import shutil
import subprocess
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
COMPONENT_DIR = REPO_ROOT / "custom_components" / "modern_milkman"
MCP_DIR = REPO_ROOT / "mcp_server" / "src" / "modern_milkman_mcp"
CARD_JS = COMPONENT_DIR / "frontend" / "modern-milkman-card.js"


def _key_tree(obj: object) -> object:
    if isinstance(obj, dict):
        return {k: _key_tree(v) for k, v in sorted(obj.items())}
    return None


class StructureTests(unittest.TestCase):
    def test_hacs_json(self) -> None:
        data = json.loads((REPO_ROOT / "hacs.json").read_text(encoding="utf-8"))
        self.assertEqual(data["name"], "Modern Milkman")
        self.assertIn("homeassistant", data)
        self.assertNotIn("render_readme", data)

    def test_manifest_json(self) -> None:
        data = json.loads((COMPONENT_DIR / "manifest.json").read_text(encoding="utf-8"))
        keys = list(data.keys())
        self.assertEqual(keys[:2], ["domain", "name"])
        self.assertEqual(keys[2:], sorted(keys[2:]))
        self.assertEqual(data["domain"], "modern_milkman")
        self.assertTrue(data["config_flow"])
        self.assertEqual(data["iot_class"], "cloud_polling")
        self.assertEqual(data["integration_type"], "service")
        self.assertEqual(data["dependencies"], sorted(data["dependencies"]))
        for dep in ("frontend", "http", "websocket_api"):
            self.assertIn(dep, data["dependencies"])

    def test_version_parity(self) -> None:
        manifest = json.loads((COMPONENT_DIR / "manifest.json").read_text(encoding="utf-8"))
        version = manifest["version"]
        const_text = (COMPONENT_DIR / "const.py").read_text(encoding="utf-8")
        m_const = re.search(r'^VERSION\s*=\s*"([^"]+)"', const_text, re.MULTILINE)
        self.assertIsNotNone(m_const)
        self.assertEqual(version, m_const.group(1))

        pyproject = (REPO_ROOT / "mcp_server" / "pyproject.toml").read_text(encoding="utf-8")
        m_pyp = re.search(r'^version\s*=\s*"([^"]+)"', pyproject, re.MULTILINE)
        self.assertIsNotNone(m_pyp)
        self.assertEqual(version, m_pyp.group(1))

        mcp_init = (MCP_DIR / "__init__.py").read_text(encoding="utf-8")
        m_init = re.search(r'^__version__\s*=\s*"([^"]+)"', mcp_init, re.MULTILINE)
        self.assertIsNotNone(m_init)
        self.assertEqual(version, m_init.group(1))

        changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn(version, changelog)

    def test_schedule_parity(self) -> None:
        ha_sched = (COMPONENT_DIR / "schedule.py").read_text(encoding="utf-8")
        mcp_sched = (MCP_DIR / "schedule.py").read_text(encoding="utf-8")
        self.assertEqual(ha_sched, mcp_sched)

    def test_strings_and_translations_match(self) -> None:
        strings = json.loads((COMPONENT_DIR / "strings.json").read_text(encoding="utf-8"))
        en = json.loads((COMPONENT_DIR / "translations" / "en.json").read_text(encoding="utf-8"))
        self.assertEqual(_key_tree(strings), _key_tree(en))

    def test_services_yaml(self) -> None:
        text = (COMPONENT_DIR / "services.yaml").read_text(encoding="utf-8")
        for svc in ("refresh_data:", "skip_delivery:", "pause_holiday:", "resume_day:", "resume_items:"):
            self.assertIn(svc, text)

    def test_workflows_exist(self) -> None:
        val = (REPO_ROOT / ".github" / "workflows" / "validate.yml").read_text(encoding="utf-8")
        self.assertIn("hassfest", val)
        self.assertIn("hacs/action", val)
        self.assertIn("!github.event.repository.private", val)

        dk = (REPO_ROOT / ".github" / "workflows" / "docker.yml").read_text(encoding="utf-8")
        self.assertIn("ghcr.io", dk)
        self.assertIn("docker/build-push-action", dk)

    def test_python_files_compile(self) -> None:
        py_files = [
            *COMPONENT_DIR.glob("*.py"),
            *MCP_DIR.glob("*.py"),
            *(REPO_ROOT / "scripts").glob("*.py"),
            *(REPO_ROOT / "tests").glob("*.py"),
        ]
        self.assertGreater(len(py_files), 10)
        for path in py_files:
            py_compile.compile(str(path), doraise=True)

    def test_frontend_card_structure_and_syntax(self) -> None:
        js_text = CARD_JS.read_text(encoding="utf-8")
        self.assertIn('const CARD_TAG = "modern-milkman-card"', js_text)
        self.assertIn("customElements.define(CARD_TAG", js_text)
        self.assertIn("window.customCards", js_text)
        self.assertIn("modern_milkman/snapshot", js_text)
        self.assertNotIn("http://", js_text)
        node = shutil.which("node")
        if node:
            res = subprocess.run(
                [node, "--check", str(CARD_JS)],
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(res.returncode, 0, msg=res.stderr or res.stdout)

    def test_brand_icon_generator(self) -> None:
        spec = importlib.util.spec_from_file_location(
            "generate_brand_icons",
            REPO_ROOT / "scripts" / "generate_brand_icons.py",
        )
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            png = mod.render_icon(32)
            self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
            (out / "test.png").write_bytes(png)
            self.assertGreater((out / "test.png").stat().st_size, 100)

    def test_no_nas_specific_leaks(self) -> None:
        forbidden = [
            re.compile(r"ugreen-nas", re.IGNORECASE),
            re.compile(r"\b192\.168\.\d+\.\d+\b"),
            re.compile(r"[\w.+-]+@gmail\.com", re.IGNORECASE),
        ]
        for path in REPO_ROOT.rglob("*"):
            if (
                not path.is_file()
                or path.suffix.lower() == ".png"
                or ".git" in path.parts
                or "__pycache__" in path.parts
                or path.name == "test_ha_structure.py"
            ):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for pattern in forbidden:
                self.assertIsNone(
                    pattern.search(text),
                    msg=f"Forbidden pattern {pattern.pattern} found in {path}",
                )


if __name__ == "__main__":
    unittest.main()
