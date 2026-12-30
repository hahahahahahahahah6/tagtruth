"""Version-mapping config: [tool.tagtruth] in a TOML file + CLI overrides.

Minimal TOML subset parser (stdlib only, works on Python 3.9+):

    [tool.tagtruth]
    ignore = ["1.36.0rc1", "0.0.0-nightly"]
    map = { "1.36.0" = "v1.36", "2.0" = "release-2.0" }

Only the [tool.tagtruth] section is read. Supported value shapes:
ignore = [ "a", "b" ]            (array of strings)
map = { "a" = "b", ... }         (inline table of string -> string)
"""
from __future__ import annotations

import os
import re

CONFIG_SECTION = "tool.tagtruth"

try:
    import tomllib
except ImportError:  # Python 3.9/3.10
    tomllib = None


def _fallback(text):
    """Parse the configuration subset on Python versions without tomllib."""
    # Tokenize strings before comments so comment contents cannot become values.
    token = re.compile(r"\s+|\#[^\n]*|\"(?:[^\"\\]|\\.)*\"|'[^']*'|[\[\]{},=]|[^\s\[\]{},=#]+")
    tokens = [m.group() for m in token.finditer(text) if not m.group().isspace() and not m.group().startswith('#')]
    pos = 0
    section = ''
    result = {'map': {}, 'ignore': []}

    def string(value):
        if value.startswith('"'):
            import json
            try:
                return json.loads(value)
            except ValueError as exc:
                raise ValueError('invalid TOML string') from exc
        if value.startswith("'") and value.endswith("'"):
            return value[1:-1]
        return None

    def value():
        nonlocal pos
        if pos >= len(tokens):
            raise ValueError('missing TOML value')
        t = tokens[pos]
        pos += 1
        if t in ('[', '{'):
            closing = ']' if t == '[' else '}'
            items = [] if t == '[' else {}
            while pos < len(tokens) and tokens[pos] != closing:
                if t == '[':
                    items.append(value())
                else:
                    key = tokens[pos]; pos += 1
                    key = string(key) if key.startswith(('"', "'")) else key
                    if pos >= len(tokens) or tokens[pos] != '=':
                        raise ValueError('invalid TOML table')
                    pos += 1
                    items[key] = value()
                if pos < len(tokens) and tokens[pos] == ',':
                    pos += 1
                elif pos >= len(tokens) or tokens[pos] != closing:
                    raise ValueError('invalid TOML collection')
            if pos >= len(tokens):
                raise ValueError('unterminated TOML collection')
            pos += 1
            return items
        return string(t) if t.startswith(('"', "'")) else None

    while pos < len(tokens):
        if tokens[pos] == '[':
            pos += 1
            if pos >= len(tokens):
                raise ValueError('invalid TOML section')
            section = tokens[pos]; pos += 1
            if pos >= len(tokens) or tokens[pos] != ']':
                raise ValueError('invalid TOML section')
            pos += 1
            continue
        key = tokens[pos]; pos += 1
        if pos >= len(tokens) or tokens[pos] != '=':
            raise ValueError('invalid TOML assignment')
        pos += 1
        val = value()
        key = string(key) if key.startswith(('"', "'")) else key
        if section == 'tool.tagtruth' and key in result:
            result[key] = val
        elif section == 'tool.tagtruth.map':
            result['map'][key] = val
    return result


def parse_tagtruth_toml(text: str) -> dict:
    """Extract and validate the tagtruth configuration."""
    text = text.lstrip('\ufeff')
    try:
        if tomllib is None:
            result = _fallback(text)
        else:
            doc = tomllib.loads(text)
            section = doc.get('tool', {}).get('tagtruth', {})
            if not isinstance(section, dict):
                raise ValueError('tool.tagtruth must be a table')
            result = {'map': section.get('map', {}), 'ignore': section.get('ignore', [])}
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError(f'invalid TOML configuration: {exc}') from exc
    if not isinstance(result['ignore'], list) or not all(isinstance(x, str) for x in result['ignore']):
        raise ValueError('ignore must be a list of strings')
    if not isinstance(result['map'], dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in result['map'].items()):
        raise ValueError('map must be a table of string keys and values')
    return result


def load_config_file(path: str) -> dict:
    """Load [tool.tagtruth] from a TOML file. Missing file -> empty config."""
    if not os.path.isfile(path):
        return {"map": {}, "ignore": []}
    with open(path, encoding="utf-8") as fh:
        return parse_tagtruth_toml(fh.read())


def find_default_config() -> str | None:
    """Return ./pyproject.toml if it exists, else None."""
    candidate = os.path.join(os.getcwd(), "pyproject.toml")
    return candidate if os.path.isfile(candidate) else None


def parse_cli_map(entries: list[str]) -> dict[str, str]:
    """Parse ['1.36.0=v1.36', ...] into a dict. Raises ValueError on bad input."""
    mapping: dict[str, str] = {}
    for entry in entries or []:
        if "=" not in entry:
            raise ValueError(f"--map expects VERSION=TAG, got {entry!r}")
        version, _, tag = entry.partition("=")
        version, tag = version.strip(), tag.strip()
        if not version or not tag:
            raise ValueError(f"--map expects VERSION=TAG, got {entry!r}")
        mapping[version] = tag
    return mapping


def merge_config(file_config: dict, cli_map: dict, cli_ignore: list[str]) -> dict:
    """Merge file config with CLI overrides (CLI wins per key)."""
    merged_map = dict(file_config.get("map") or {})
    merged_map.update(cli_map or {})
    merged_ignore = list(file_config.get("ignore") or [])
    for item in cli_ignore or []:
        if item not in merged_ignore:
            merged_ignore.append(item)
    return {"map": merged_map, "ignore": merged_ignore}
