# rainloader

Convert Rainmeter skins (`.ini`) into Übersicht widgets (`.jsx`) on macOS.

## Usage

```bash
# Convert a skin to a widget file
rainloader convert ~/Skins/MySkin/MySkin.ini

# Convert into your Übersicht widgets folder
rainloader convert skin.ini -o "/Users/jake/Library/Application Support/Übersicht/widgets/skin.jsx"

# Review warnings before writing anything
rainloader convert skin.ini --dry-run
```

### Flags (consistent across subcommands)

```
-v/--verbose   show full error traces        --json      machine-readable output
-q/--quiet     errors only                   --no-color  disable colored output
convert -o <path>   write the .jsx to a file (default stdout)
convert --dry-run   preview; write nothing
convert --force     overwrite existing output file
```

Exit codes: `0` success, `1` parse/conversion errors, `2` usage/output-path errors.

## Design notes

- Piped output is plain; TTY output uses colors (auto-detected, respects `NO_COLOR`).
- Errors always name the next action ("Fix: …"). Stack traces only via `--verbose`.
- Supports: String/Image/Bar/Line/Shape meters, Time/other measures converted to widget state keys.
- Unsupported meters produce clear warnings instead of silently breaking the widget.

## Install / develop

```bash
pip install -e .          # installs the `rainloader` entry point
pytest tests/             # run tests
```

Requires Python >= 3.10.
