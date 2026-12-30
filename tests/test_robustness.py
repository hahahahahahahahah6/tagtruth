import io
import json
import tarfile
import zipfile
from urllib.error import HTTPError

import pytest

from tagtruth import config, http
from tagtruth.checker import check_package, OK, IGNORED, MISSING_TAG
from tagtruth.cli import main, parse_repo
from tagtruth.github import fetch_github_tags, next_link
from tagtruth.http import FetchError
from tagtruth.pypi import fetch_pypi_info
from tagtruth.sdist import sdist_pkg_info_version
from tagtruth.versions import normalize_version, version_key


def test_version_order_and_normalization():
    versions = ['1.0.dev1', '1.0a1.dev1', '1.0a1', '1.0b1', '1.0rc1', '1.0', '1.0+abc', '1.0.post1', '9.9', '1!2.0']
    assert sorted(versions, key=version_key) == versions
    assert version_key('1.0') == version_key('1.0.0')
    assert normalize_version('1!V2.0') != normalize_version('2')  # invalid spelling
    assert normalize_version('v1!2.0.0+local') == '2'
    assert normalize_version('1.0-preview1') == normalize_version('1.0rc1')
    assert sorted(['odd release', '1.0'], key=version_key)[0] == 'odd release'


def test_matching_limits_and_mapping():
    results = check_package(['3', '2', '1'], {'v2.0', '1.0'}, ignore=['3'], limit=1)
    assert [x.verdict for x in results] == [IGNORED, OK]
    assert results[1].found_tag == 'v2.0'
    assert check_package(['1.0rc1'], {'v1.0-rc1'})[0].verdict == OK
    assert check_package(['1!2.0'], {'v2.0'})[0].verdict == OK
    assert check_package(['1'], {'v1'}, mapping={'1': '1.0'})[0].verdict == MISSING_TAG
    with pytest.raises(ValueError):
        check_package([], set(), limit=0)


def test_pypi_shapes_yanked_and_quoting():
    seen = []
    def get(url):
        seen.append(url)
        return json.dumps({'releases': {'1': [], '2': [{'packagetype': 'sdist', 'url': 'old', 'yanked': True}, {'packagetype': 'sdist', 'url': 'new'}]}}).encode(), {}
    assert fetch_pypi_info('x/y', get) == {'versions': ['2'], 'sdist_url': {'2': 'new'}}
    assert 'x%2Fy' in seen[0]
    for data in ([], {'releases': []}, {}):
        with pytest.raises(FetchError):
            fetch_pypi_info('x', lambda url: (json.dumps(data).encode(), {}))


def test_github_pagination_and_link():
    assert next_link('<https://x>; type="x"; rel=next') == 'https://x'
    urls = []
    def get(url):
        urls.append(url)
        return b'[{"name": 123}, {"name": "good"}]', {'Link': '<https://x>; rel=next'}
    with pytest.raises(FetchError):
        fetch_github_tags('a/b', 'r/x', get)
    assert 'a%2Fb/r%2Fx' in urls[0]
    assert fetch_github_tags('a', 'b', lambda url: (b'[{"name": []}, {"name": "ok"}]', {})) == {'ok'}


def test_http_token_and_rate_limit(monkeypatch):
    monkeypatch.setenv('GITHUB_TOKEN', 'secret')
    requests = []
    class Response:
        headers = {}
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self, *args): return b''
    def open_url(req, timeout):
        requests.append(req)
        return Response()
    monkeypatch.setattr(http.urllib.request, 'urlopen', open_url)
    http.fetch('https://api.github.com/test')
    http.fetch('https://example.com/test')
    assert requests[0].get_header('Authorization') == 'Bearer secret'
    assert requests[1].get_header('Authorization') is None
    def fail(req, timeout):
        raise HTTPError(req.full_url, 429, 'limit', {}, None)
    monkeypatch.setattr(http.urllib.request, 'urlopen', fail)
    with pytest.raises(FetchError, match='rate limit.*GITHUB_TOKEN'):
        http.fetch('https://api.github.com/test')


@pytest.mark.parametrize('fallback', [False, True])
def test_config_variants(monkeypatch, fallback):
    if fallback:
        monkeypatch.setattr(config, 'tomllib', None)
    text = "\ufeff[tool.tagtruth]\nignore = [\n '1', # 'ignored comment'\n \"2\",\n]\n[tool.tagtruth.map]\n'1' = 'release-1'\nabc = \"tag\"\n"
    assert config.parse_tagtruth_toml(text) == {'ignore': ['1', '2'], 'map': {'1': 'release-1', 'abc': 'tag'}}
    assert config.parse_tagtruth_toml("[tool.tagtruth]\nmap = { a = 'b', 'c' = 'd' }\n")['map'] == {'a': 'b', 'c': 'd'}
    for bad in ('ignore = [1]', "map = { a = 1 }"):
        with pytest.raises(ValueError):
            config.parse_tagtruth_toml('[tool.tagtruth]\n' + bad)


@pytest.mark.parametrize('extension,mode', [('tar.gz', 'w:gz'), ('tgz', 'w:gz'), ('tar.bz2', 'w:bz2'), ('tar.xz', 'w:xz'), ('tar', 'w')])
def test_tar_archives(extension, mode):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode=mode) as tar:
        for name, content in [('x/deep/PKG-INFO', b'Version: 9'), ('PKG-INFO', b'version: 1.0')]:
            info = tarfile.TarInfo(name); info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
    assert sdist_pkg_info_version('https://x/a.' + extension + '?q=1#x', lambda *a, **kw: (data.getvalue(), {})) == '1.0'


def test_zip_size_limit():
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w') as z:
        z.writestr('PKG-INFO', b'x' * (1024 * 1024 + 1))
    with pytest.raises(FetchError, match='size limit'):
        sdist_pkg_info_version('https://x/a.zip', lambda *a, **kw: (data.getvalue(), {}))


def test_repo_and_cli_errors(tmp_path, monkeypatch, capsys):
    assert parse_repo('https://github.com/a/b.git/') == ('a', 'b')
    for bad in ('a/b/c', '/b', 'a/', 'https://example.com/a/b'):
        with pytest.raises(ValueError): parse_repo(bad)
    args = ['check', '--package', 'x', '--repo', 'a/b']
    assert main(args + ['--config', str(tmp_path / 'missing')]) == 2
    bad = tmp_path / 'bad.toml'; bad.write_text('[tool.tagtruth\n')
    assert main(args + ['--config', str(bad)]) == 2
    monkeypatch.setattr('tagtruth.cli.fetch_pypi_info', lambda name: {'versions': [], 'sdist_url': {}})
    assert main(args) == 2


def test_deep_equivalence_and_mapped_tag():
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w') as archive:
        archive.writestr('PKG-INFO', 'Version: 1.0.0\n')
    get = lambda *args, **kwargs: (data.getvalue(), {})
    kwargs = {'deep': True, 'sdist_url': {'1.0': 'https://x/a.zip'}, 'get': get}
    assert check_package(['1.0'], {'v1.0.0'}, **kwargs)[0].verdict == OK
    assert check_package(['1.0'], {'release-1'}, mapping={'1.0': 'release-1'}, **kwargs)[0].verdict == OK


def test_broken_pipe_returns_one(monkeypatch):
    import tagtruth.cli as cli
    monkeypatch.setattr(cli, 'cmd_check', lambda args: (_ for _ in ()).throw(BrokenPipeError()))
    class Output:
        def close(self): pass
    monkeypatch.setattr(cli.sys, 'stdout', Output())
    assert cli.main(['check', '--package', 'x', '--repo', 'a/b']) == 1
