"""Dependency-free, PEP 440-inspired version ordering and normalization."""
from __future__ import annotations

import re

_PATTERN = re.compile(r'''^v?(?:(\d+)!)?(\d+(?:\.\d+)*)(?:[-_.]?(a|alpha|b|beta|c|rc|pre|preview)[-_.]?(\d*))?(?:(?:-(\d+))|(?:[-_.]?(post|rev|r)[-_.]?(\d*)))?(?:[-_.]?dev[-_.]?(\d*))?(?:\+([a-z0-9]+(?:[-_.][a-z0-9]+)*))?$''', re.I | re.X)
_LABEL = {'alpha': 'a', 'beta': 'b', 'c': 'rc', 'pre': 'rc', 'preview': 'rc'}


def strip_tag_prefix(tag: str) -> str:
    name = tag.strip()
    return name[1:] if len(name) > 1 and name[0] in 'vV' and name[1].isdigit() else name


def _parse(version):
    return _PATTERN.fullmatch(version.strip())


def normalize_version(version: str) -> str:
    """Canonicalize recognized versions for tag equivalence, ignoring epoch/local."""
    m = _parse(version)
    if not m:
        return strip_tag_prefix(version).lower()
    release = [int(x) for x in m[2].split('.')]
    while len(release) > 1 and release[-1] == 0:
        release.pop()
    out = '.'.join(map(str, release))
    if m[3]:
        label = m[3].lower()
        out += _LABEL.get(label, label) + str(int(m[4] or 0))
    if m[5] is not None or m[6]:
        out += '.post' + str(int(m[5] or m[7] or 0))
    if m[8] is not None:
        out += '.dev' + str(int(m[8] or 0))
    return out


def version_key(version: str) -> tuple:
    """Comparable key; unrecognized strings sort below recognized versions."""
    m = _parse(version)
    if not m:
        return (0, version.casefold(), version)
    release = [int(x) for x in m[2].split('.')]
    while len(release) > 1 and release[-1] == 0:
        release.pop()
    label = _LABEL.get((m[3] or '').lower(), (m[3] or '').lower())
    pre = (1, {'a': 0, 'b': 1, 'rc': 2}[label], int(m[4] or 0)) if label else ((0, 0, 0) if m[8] is not None and not (m[5] is not None or m[6]) else (2, 0, 0))
    post = (1, int(m[5] or m[7] or 0)) if m[5] is not None or m[6] else (0, 0)
    dev = (0, int(m[8] or 0)) if m[8] is not None else (1, 0)
    local = tuple((1, int(x)) if x.isdigit() else (0, x) for x in re.split(r'[-_.]', m[9].lower())) if m[9] else ()
    return (1, int(m[1] or 0), tuple(release), pre, post, dev, local)


def sort_versions_newest_first(versions) -> list[str]:
    return sorted(set(versions), key=version_key, reverse=True)
