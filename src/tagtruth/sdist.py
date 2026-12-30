"""Download an sdist and read its PKG-INFO Version (stdlib only)."""
from __future__ import annotations

import io
import re
import tarfile
import zipfile
from urllib.parse import urlsplit

from .http import FetchError, fetch

MAX_PKG_INFO_BYTES = 1024 * 1024
MAX_SDIST_BYTES = 100 * 1024 * 1024
_VERSION_RE = re.compile(r"^Version:\s*(.+?)\s*$", re.MULTILINE | re.IGNORECASE)


def _pkg_info_version(text: str) -> str:
    match = _VERSION_RE.search(text)
    if not match:
        raise FetchError("sdist PKG-INFO has no Version field")
    return match.group(1)


def sdist_pkg_info_version(url: str, get=fetch) -> str:
    """Download an sdist and return the Version from its PKG-INFO.

    Supports .zip, .tar.gz and .tgz. Raises FetchError on any problem.
    """
    body, _ = get(url, limit=MAX_SDIST_BYTES)
    name = urlsplit(url).path.rsplit("/", 1)[-1].lower()
    def is_pkg_info(path):
        return path.rstrip('/').split('/')[-1] == 'PKG-INFO'
    def depth(path):
        return (len([part for part in path.split('/') if part and part != '.']), path)
    try:
        if name.endswith('.zip'):
            with zipfile.ZipFile(io.BytesIO(body)) as zf:
                candidates = [item for item in zf.infolist() if not item.is_dir() and is_pkg_info(item.filename)]
                if not candidates:
                    raise FetchError(f"sdist {url}: no PKG-INFO found")
                member = min(candidates, key=lambda item: depth(item.filename))
                if member.file_size > MAX_PKG_INFO_BYTES:
                    raise FetchError(f"sdist {url}: PKG-INFO exceeds size limit")
                with zf.open(member) as extracted:
                    data = extracted.read(MAX_PKG_INFO_BYTES + 1)
        elif name.endswith(('.tar.gz', '.tgz', '.tar.bz2', '.tar.xz', '.tar')):
            with tarfile.open(fileobj=io.BytesIO(body), mode='r:*') as tf:
                candidates = [item for item in tf.getmembers() if item.isfile() and is_pkg_info(item.name)]
                if not candidates:
                    raise FetchError(f"sdist {url}: no PKG-INFO found")
                member = min(candidates, key=lambda item: depth(item.name))
                if member.size > MAX_PKG_INFO_BYTES:
                    raise FetchError(f"sdist {url}: PKG-INFO exceeds size limit")
                extracted = tf.extractfile(member)
                if extracted is None:
                    raise FetchError(f"sdist {url}: cannot read PKG-INFO")
                with extracted:
                    data = extracted.read(MAX_PKG_INFO_BYTES + 1)
        else:
            raise FetchError(f"sdist {url}: unsupported archive type")
        if len(data) > MAX_PKG_INFO_BYTES:
            raise FetchError(f"sdist {url}: PKG-INFO exceeds size limit")
        text = data.decode('utf-8', 'replace')
    except (zipfile.BadZipFile, tarfile.TarError, EOFError, OSError) as exc:
        raise FetchError(f"sdist {url}: unreadable archive: {exc}") from exc
    return _pkg_info_version(text)
