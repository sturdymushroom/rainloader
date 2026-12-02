"""Parse Rainmeter skin .ini files into structured sections."""
from __future__ import annotations

import re
from dataclasses import dataclass, field


class RainmeterParseError(ValueError):
    """Raised when a skin file cannot be parsed. Message names the fix."""


@dataclass
class Section:
    name: str
    keys: dict[str, str] = field(default_factory=dict)

    def get(self, key: str, default: str | None = None) -> str | None:
        return self.keys.get(key, default)

    def getint(self, key: str, default: int = 0) -> int:
        try:
            return int(self.keys.get(key, default))
        except (TypeError, ValueError):
            return default

    def getfloat(self, key: str, default: float = 0.0) -> float:
        try:
            return float(self.keys.get(key, default))
        except (TypeError, ValueError):
            return default


@dataclass
class Skin:
    sections: list[Section] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def get(self, name: str) -> Section | None:
        """Case-insensitive section lookup (Rainmeter treats names case-insensitively)."""
        lower = name.lower()
        for s in self.sections:
            if s.name.lower() == lower:
                return s
        return None

    def sections_of_type(self, type_name: str) -> list[Section]:
        t = type_name.lower()
        return [s for s in self.sections if (s.get("Type") or s.get("type") or "").lower() == t]


def parse_ini(text: str, source: str = "input", strict: bool = False) -> Skin:
    """Parse Rainmeter .ini text. Raises RainmeterParseError with actionable hints."""
    skin = Skin()
    current: Section | None = None
    lineno = 0
    for raw in text.splitlines():
        lineno += 1
        line = raw.strip()
        if not line or line.startswith((";", "#")):
            continue
        if line.startswith("[") and line.endswith("]"):
            name = line[1:-1].strip()
            if not name:
                raise RainmeterParseError(
                    f"{source}:{lineno}: empty section name '[]'.\n"
                    "Fix: every section needs a name, e.g. [MeterTemperature]"
                )
            current = Section(name=name)
            skin.sections.append(current)
            continue
        if current is None:
            message = (
                f"{source}:{lineno}: key/value '{line}' appears before any [Section].\n"
                "Fix: add a section header like [Rainmeter] at the top of the file."
            )
            if strict:
                raise RainmeterParseError(message)
            skin.warnings.append(f"[leniency] {message} Line skipped.")
            continue
        if "=" not in line:
            message = (
                f"{source}:{lineno}: stray line '{line}' in section "
                f"[{current.name}] is not a key=value pair.\n"
                "Fix: use key=value syntax, e.g. FontName=Segoe UI"
            )
            if strict:
                raise RainmeterParseError(message)
            skin.warnings.append(f"[leniency] {message} Line skipped.")
            continue
        key, _, value = line.partition("=")
        current.keys[key.strip()] = value.strip()
    return skin


def load_file(path: str, strict: bool = False) -> Skin:
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            text = f.read()
    except FileNotFoundError:
        raise RainmeterParseError(
            f"Skin file not found: {path}\nFix: check the path or run "
            f"`rainloader convert --list-skins` to see available skins."
        ) from None
    except IsADirectoryError:
        raise RainmeterParseError(
            f"{path} is a directory, not a skin file.\n"
            f"Fix: pass the path to a .ini file, e.g. `rainloader convert {path}/*.ini`."
        ) from None
    except UnicodeDecodeError as e:
        raise RainmeterParseError(
            f"{path} is not valid UTF-8 ({e}).\n"
            "Fix: re-save the skin as UTF-8 and retry, or convert it with `iconv -f UTF-16 -t UTF-8`."
        ) from None
    return parse_ini(text, source=path, strict=strict)
