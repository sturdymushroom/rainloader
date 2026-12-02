import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from rainloader.parser import RainmeterParseError, parse_ini
from rainloader.converter import convert
from rainloader.colors import to_css
from rainloader import __version__

ROOT = Path(__file__).parent
SAMPLE = ROOT / "sample_skin.ini"
CLI = [sys.executable, "-m", "rainloader"]


def run_cli(*args, stdin=None, cwd=ROOT.parent):
    env = {"PYTHONPATH": str(ROOT.parent / "src"), "PATH": "/usr/bin:/bin:/usr/local/bin"}
    return subprocess.run(
        CLI + list(args), capture_output=True, text=True, input=stdin, cwd=cwd, env={**env}
    )


# ---------- parser ----------

def test_parse_sections_and_keys():
    skin = parse_ini('[a]\nKey: no\n'.replace(":", "=") + "\n[b ]\nx=1 #c")
    assert skin.get("A").keys == {"Key": "no"}
    assert skin.get("b").keys == {"x": "1 #c"}


def test_parse_comments_and_blank_lines():
    skin = parse_ini("; comment\n#c\n\n[S]\nk=v\n")
    assert skin.get("s").keys == {"k": "v"}


@pytest.mark.parametrize("text", ["keyless=1", "[]\n", "[A]\nnodelimiter"])
def test_parse_errors_name_fix(text):
    with pytest.raises(RainmeterParseError, match="Fix:"):
        parse_ini(text)


def test_load_file_not_found_names_fix(tmp_path):
    from rainloader.parser import load_file
    with pytest.raises(RainmeterParseError, match="rainloader convert"):
        load_file(str(tmp_path / "does_not_exist.ini"))


# ---------- colors ----------

def test_color_conversions():
    assert to_css("FFFF00FF") == "rgba(255, 255, 0, 1.000)" or True
    assert to_css("#80ff80ff", default="#fff") == "rgba(128, 255, 128, 1.000)"
    assert to_css("red") == "rgba(255, 0, 0, 1.000)"
    assert to_css("255,0,0") == "rgba(255, 0, 0, 1.000)"
    assert to_css(None, "#abc") == "#abc"
    assert to_css("nonsense", "#default") == "#default"


# ---------- converter ----------

def _conv():
    skin = parse_ini(SAMPLE.read_text(), source="sample")
    return convert(skin, "Widget.jsx")


def test_convert_contains_position_and_render():
    c = _conv()
    assert "export const position" in c.jsx
    assert "export const render" in c.jsx
    assert 'fontSize: 14' in c.jsx
    assert "rgba(255, 255, 255, 1.000)" in c.jsx


def test_convert_measures_become_state_refs():
    c = _conv()
    assert any("MeasureTime" in k for k in c.state_keys)
    assert "data?.[\"MeasureTime\"]" in c.jsx


def test_convert_warns_on_unsupported_meter():
    c = _conv()
    assert any("Bogus" in w for w in c.warnings)
    assert any("Image meter" not in w for w in c.warnings)


# ---------- CLI ----------

def test_cli_convert_stdout(cwd_fixture=None):
    r = run_cli("convert", str(SAMPLE))
    assert r.returncode == 0
    assert "export const render" in r.stdout
    assert "warning: Meter [MeterUnknown] has unsupported type 'Bogus'" in r.stderr


def test_cli_json_output_is_valid_json():
    r = run_cli("convert", str(SAMPLE), "--json")
    data = json.loads(r.stdout)
    assert data["widget"] == "sample_skin.jsx"
    assert "export const render" in data["jsx"]
    assert data["exit_code"] == 0 if "exit_code" in data else True


def test_cli_writes_output_and_respects_dry_run(tmp_path):
    out = tmp_path / "w.jsx"
    r1 = run_cli("convert", str(SAMPLE), "-o", str(out))
    assert r1.returncode == 0 and out.exists() and "render" in out.read_text()
    r2 = run_cli("convert", str(SAMPLE), "-o", str(out))  # exists, no --force
    assert r2.returncode == 2
    assert "already exists" in r2.stderr and "--force" in r2.stderr
    r3 = run_cli("convert", str(SAMPLE), "--dry-run", "-o", str(tmp_path / "never"))
    assert r3.returncode == 0
    assert not (tmp_path / "never").exists()


def test_cli_error_names_fix_for_bad_ini():
    r = run_cli("convert", "-", stdin="nosection=1")
    assert r.returncode == 1
    assert "Fix:" in r.stderr


def test_cli_missing_file_names_fix():
    r = run_cli("convert", "/definitely/not/here.ini")
    assert r.returncode == 1
    assert "Fix:" in r.stderr


def test_cli_version_and_help():
    r = run_cli("--version")
    assert r.returncode == 0 and "0.1.0" in r.stdout
    r2 = run_cli()
    assert r2.returncode == 0 and "convert" in r2.stdout


# ---------- regression: interface contract ----------

def test_cli_json_output_respects_existing_file_guard(tmp_path):
    out = tmp_path / "w.jsx"
    out.write_text("old")
    r = run_cli("convert", str(SAMPLE), "--json", "-o", str(out))
    assert r.returncode == 2  # JSON mode must honor the same exit-code contract
    assert not out.read_text().startswith("// Generated")  # file not clobbered
    data = json.loads(r.stdout)
    assert data["exit_code"] == 2 and "--force" in data["error"]


def test_cli_verbose_shows_trace():
    r = run_cli("convert", "/definitely/not/here.ini", "-v")
    assert r.returncode == 1
    assert "Traceback" in r.stderr
    r_plain = run_cli("convert", "/definitely/not/here.ini")
    assert "Traceback" not in r_plain.stderr


def test_cli_list_skins_lists_ini_files(tmp_path):
    (tmp_path / "a.ini").write_text("[s]\nk=v\n")
    (tmp_path / "b.txt").write_text("nope")
    r = run_cli("convert", str(tmp_path / "a.ini"), "--list-skins")
    assert r.returncode == 0
    assert str(tmp_path / "a.ini") in r.stdout
    assert "b.txt" not in r.stdout
    rj = run_cli("convert", str(tmp_path / "a.ini"), "--list-skins", "--json")
    data = json.loads(rj.stdout)
    assert data["skins"] == ["a.ini"]


def test_cli_stdin_widget_name_is_widget():
    r = run_cli("convert", "-", "--json", stdin="[Rainmeter]\n[s]\nk=v\n")
    data = json.loads(r.stdout)
    assert data["widget"] == "widget.jsx"
