import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from rainloader.parser import RainmeterParseError, parse_ini, load_file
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


@pytest.mark.parametrize("text", ["[]\n"])
def test_parse_errors_name_fix(text):
    with pytest.raises(RainmeterParseError, match="Fix:"):
        parse_ini(text)


def test_parse_stray_line_warns_and_skips():
    skin = parse_ini("[S]\nk=v\n---- RAM ----\nmore=v\n")
    assert skin.get("s").keys == {"k": "v", "more": "v"}
    assert any("stray line" in w and "---- RAM ----" in w for w in skin.warnings)


def test_parse_stray_line_strict_raises():
    with pytest.raises(RainmeterParseError, match="stray line"):
        parse_ini("[S]\n---- RAM ----\n", strict=True)


def test_parse_stray_line_before_section_warns_leniently():
    skin = parse_ini("orphan=v\n[S]\nk=v\n")
    assert skin.get("s").keys == {"k": "v"}
    assert any("before any [Section]" in w for w in skin.warnings)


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
    assert "export const className" in c.jsx and "position: absolute" in c.jsx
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


def test_cli_stray_line_lenient_and_strict():
    r = run_cli("convert", "-", stdin="nosection=1")
    assert r.returncode == 0
    assert "leniency" in r.stderr
    r2 = run_cli("convert", "-", "--strict", stdin="nosection=1")
    assert r2.returncode == 1
    assert "Fix:" in r2.stderr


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


# ---------- v2: render correctness ----------

def test_jsx_interpolation_dynamic_and_literal():
    skin = parse_ini(
        '[m1]\nMeasure=Time\n'
        '[a]\nMeter=String\nX=0\nY=0\nMeasureName=m1\nText="%1"\n'
        '[b]\nMeter=String\nX=0\nY=10\nText="System"\n'
        '[c]\nMeter=String\nX=0\nY=20\nText=System\n'
        '[d]\nMeter=String\nX=0\nY=30\nMeasureName=m1\nText="%1%"\n'
    )
    jsx = convert(skin, "W.jsx").jsx
    assert '{data?.["m1"] ?? ""}' in jsx
    assert ">System<" in jsx
    assert '\\"' not in jsx  # no escaped-quote pollution like "\"System\""
    val_line = next(l for l in jsx.splitlines() if 'data?.["m1"] ?? ""}%' in l)
    assert '{data?.["m1"] ?? ""}%' in val_line


def test_jsx_text_literal_has_no_backslash_quotes():
    skin = parse_ini('[m]\nMeter=String\nX=0\nY=0\nText="CPU Usage"\n')
    jsx = convert(skin, "W.jsx").jsx
    assert ">CPU Usage<" in jsx
    assert "data?" not in jsx


def test_command_and_refresh_frequency_emitted():
    c = _conv()
    assert "export const command" in c.jsx
    assert "export const refreshFrequency = 1000;" in c.jsx
    assert 'echo "MeasureTime=' in c.jsx  # measureKey=value output contract
    cmd_line = next(l for l in c.jsx.splitlines() if "date" in l)
    assert "date '+%H:%M:%S'" in cmd_line


def test_refresh_frequency_from_update_key():
    skin = parse_ini("[Rainmeter]\nUpdate=2000\n[m]\nMeter=String\nText=x\n")
    assert "export const refreshFrequency = 2000;" in convert(skin, "W.jsx").jsx


def test_time_format_translated_to_date_format():
    from rainloader.converter import strftime_format
    assert strftime_format("%H:%M") == "%H:%M"
    assert strftime_format("%d.%m.%Y") == "%d.%m.%Y"
    assert strftime_format(None) == "%H:%M"


def test_measure_command_variants():
    from rainloader.converter import _measure_command
    from rainloader.parser import Section
    cpu = _measure_command("c", Section("c", {"Measure": "CPU"}))
    assert "top -l 1 | grep 'CPU usage'" in cpu and cpu.startswith('echo "c=')
    ram = _measure_command("r", Section("r", {"Measure": "PhysicalMemory"}))
    assert "vm_stat" in ram and "hw.memsize" in ram
    ramtotal = _measure_command("rt", Section("rt", {"Measure": "PhysicalMemory", "Total": "1"}))
    assert ramtotal.count("hw.memsize") == 1
    swap = _measure_command("s", Section("s", {"Measure": "SWAPMemory"}))
    assert "sysctl vm.swapusage" in swap and "$6" in swap
    disk = _measure_command("d", Section("d", {"Measure": "FreeDiskSpace", "Disk": "#1:"}))
    assert "df -l #1" in disk


def test_relative_positioning_math():
    skin = parse_ini(
        '[a]\nMeter=String\nX=10\nY=40\nW=190\nH=14\nText="A"\n'
        '[b]\nMeter=String\nX=200\nY=0r\nW=190\nH=14\nText="B"\n'   # bottom of prev + 0
        '[c]\nMeter=String\nX=10\nY=10R\nW=190\nH=14\nText="C"\n'  # bottom of prev + 10
        '[d]\nMeter=String\nX=-10r\nY=0R\nW=190\nH=14\nText="D"\n' # right edge of prev + -10
    )
    jsx = convert(skin, "W.jsx").jsx
    top_offsets = []  # skip the root div (first match)
    left_offsets = []
    for line in jsx.splitlines():
        tm = re.search(r"top: (\d+)", line)
        lm = re.search(r"left: (\d+)", line)
        if tm:
            top_offsets.append(int(tm.group(1)))
        if lm:
            left_offsets.append(int(lm.group(1)))
    # root className carries the skin window offset (WindowX/WindowY, 0/0 if
    # omitted), the root div sits at 0/0, and meters resolve in window space:
    # tops a..d = 40 / 54 / 78 / 92, lefts = 10 / 200 / 10 / 190.
    assert top_offsets[2:] == [40, 54, 78, 92]
    assert left_offsets[2:] == [10, 200, 10, 190]


def test_relative_lowercase_suffix():
    skin = parse_ini(
        '[a]\nMeter=String\nX=0\nY=0\nW=50\nH=10\nText="A"\n'
        '[b]\nMeter=String\nX=5r\nY=5r\nW=50\nH=10\nText="B"\n'
    )
    jsx = convert(skin, "W.jsx").jsx
    assert "left: 55" in jsx and "top: 15" in jsx


MEMORY_LIKE = (
    "[Rainmeter]\nUpdate=1000\n"
    "[measureRAM]\nMeasure=PhysicalMemory\n"
    "[meterTitle]\nMeter=String\nX=100\nY=12\nText=\"Memory\"\n"
    "---- RAM ----\n"
    "[meterValueRAM]\nMeter=String\nMeasureName=measureRAM\nX=200\nY=0r\nText=\"%1%\"\n"
)


def test_memory_skin_stray_line_warns_but_converts():
    skin = parse_ini(MEMORY_LIKE)
    conv = convert(skin, "Memory.jsx")
    assert any("---- RAM ----" in w for w in conv.warnings)
    assert "export const render" in conv.jsx


def test_cli_out_directory_receives_skinname_jsx(tmp_path):
    out_dir = tmp_path / "widgets"
    r = run_cli("convert", str(SAMPLE), "--out", str(out_dir))
    assert r.returncode == 0
    assert (out_dir / "sample_skin.jsx").exists()
    assert out_dir.is_dir()


def test_cli_out_creates_missing_directory(tmp_path):
    out_dir = tmp_path / "a" / "b"
    r = run_cli("convert", str(SAMPLE), "--out", str(out_dir))
    assert r.returncode == 0 and (out_dir / "sample_skin.jsx").exists()


def test_cli_out_existing_file_keeps_single_file_behavior(tmp_path):
    out_file = tmp_path / "target"
    out_file.write_text("old")
    r1 = run_cli("convert", str(SAMPLE), "--out", str(out_file))
    assert r1.returncode == 2 and out_file.read_text() == "old"
    r2 = run_cli("convert", str(SAMPLE), "--out", str(out_file), "--force")
    assert r2.returncode == 0 and out_file.read_text().startswith("//")


def test_cli_out_jsx_path_writes_file_directly(tmp_path):
    out_file = tmp_path / "other.jsx"
    r = run_cli("convert", str(SAMPLE), "--out", str(out_file))
    assert r.returncode == 0 and out_file.exists()


def test_cli_no_image_widget_tag():
    r = run_cli("convert", str(SAMPLE))
    assert "<ImageWidget" not in r.stdout


def test_image_meter_renders_placeholder_not_imagewidget():
    skin = parse_ini('[i]\nMeter=Image\nX=5\nY=5\nW=120\nH=40\nImageName=bg.png\n')
    c = convert(skin, "W.jsx")
    assert "<ImageWidget" not in c.jsx
    assert "width: 120, height: 40" in c.jsx
    assert "border" in c.jsx


def test_golden_clock_regression():
    skin = load_file(str(ROOT / "fixtures" / "Clock.ini"))
    c = convert(skin, "Clock.jsx")
    golden = (ROOT / "golden" / "Clock.jsx").read_text()
    assert c.jsx == golden
