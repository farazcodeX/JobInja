"""Launcher-specific preflight and failure paths; never contact an external service."""
from dataclasses import asdict
import os
from pathlib import Path
import socket
import subprocess
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import local_preflight as pf
import local_launcher as launcher


def test_entrypoints_and_project_discovery(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert launcher.ROOT == ROOT
    assert pf.project_check(ROOT).status == 'PASS'
    assert pf.entry_check(ROOT).status == 'PASS'
    missing = tmp_path/'پروژه با فاصله'; missing.mkdir()
    assert pf.project_check(missing).blocking
    assert pf.entry_check(missing).blocking
    for name in ('start.bat','start.sh'):
        text = (ROOT/name).read_text(encoding='utf-8')
        assert 'scripts' in text and 'local_launcher.py' in text
        assert 'taskkill' not in text and 'killall' not in text
    assert '%~dp0' in (ROOT/'start.bat').read_text()
    assert 'dirname "$0"' in (ROOT/'start.sh').read_text()


def test_structured_check_contract():
    assert set(asdict(pf.result('example', False, 'failed', 'fix'))) == {'id','status','message','remediation','blocking'}


def test_interpreter_selection(tmp_path, monkeypatch):
    good = tmp_path/'python good'; bad = tmp_path/'python old'
    values = {('broken',): None, ('old',): ((3,12),bad,tmp_path,tmp_path,'CPython'), ('good',): ((3,13),good,tmp_path,tmp_path,'CPython')}
    monkeypatch.setattr(pf,'probe_python',lambda args: values[tuple(args)])
    assert pf.detect_python([['broken'],['old'],['good']])[0] == good
    assert pf.detect_python([['old']])[1].blocking
    assert pf.detect_python([['broken']])[1].blocking


def test_real_probe_missing_executable(tmp_path):
    assert pf.probe_python([str(tmp_path/'missing')]) is None


def test_venv_validation_preserves_existing(tmp_path, monkeypatch):
    assert pf.venv_check(tmp_path).status == 'WARNING'
    folder = tmp_path/'.venv'; folder.mkdir()
    marker = folder/'marker'; marker.write_text('preserve')
    assert pf.venv_check(tmp_path).blocking
    (folder/'pyvenv.cfg').touch()
    exe = pf.venv_executable(tmp_path); exe.parent.mkdir(); exe.touch()
    monkeypatch.setattr(pf,'probe_python',lambda _: ((3,13),exe,folder,tmp_path,'CPython'))
    assert pf.venv_check(tmp_path).status == 'PASS'
    monkeypatch.setattr(pf,'probe_python',lambda _: ((3,13),exe,tmp_path,tmp_path,'CPython'))
    assert pf.venv_check(tmp_path).blocking
    assert marker.read_text() == 'preserve'


def test_environment_creation_and_failure(tmp_path, monkeypatch):
    commands=[]
    def run(cmd, **kwargs):
        commands.append(cmd); return SimpleNamespace(returncode=0)
    monkeypatch.setattr(pf,'run',run)
    launcher.create_environment(Path('python'),tmp_path,{})
    assert commands[-1][-2:] == ['venv',str(tmp_path/'.venv')]
    monkeypatch.setattr(pf,'run',lambda *a,**k: SimpleNamespace(returncode=1))
    with pytest.raises(launcher.LaunchError, match='preserved'):
        launcher.create_environment(Path('python'),tmp_path,{})


def test_pinned_requirements_reuse_authoritative_files():
    assert pf.requirements_file('demo',{}) == 'requirements-demo.txt'
    assert pf.requirements_file('real',{}) == 'requirements.txt'
    assert pf.requirements_file('real',{'JOBINJA_EMPLOYER_CONTRACT':'configured'}) == 'requirements-browser.txt'
    assert ('playwright','1.65.3') in pf.requirements(ROOT,'requirements-browser.txt')
    assert dict(pf.requirements(ROOT,'requirements-demo.txt')) == {'Flask':'3.1.3','Werkzeug':'3.1.9','pydantic':'2.14.4','PyMuPDF':'1.26.7','lxml':'6.2.1','python-docx':'1.2.0','openpyxl':'3.1.5'}


def test_dependency_missing_mismatch_import(tmp_path, monkeypatch):
    (tmp_path/'requirements-demo.txt').write_text('Flask==3.1.3\n')
    monkeypatch.setattr(pf.metadata,'version',lambda _: '3.1.3')
    monkeypatch.setattr(pf,'import_module',lambda _: None)
    assert pf.dependency_check(tmp_path,'requirements-demo.txt').status == 'PASS'
    monkeypatch.setattr(pf.metadata,'version',lambda _: '0')
    assert pf.dependency_check(tmp_path,'requirements-demo.txt').blocking
    def missing(_): raise pf.metadata.PackageNotFoundError()
    monkeypatch.setattr(pf.metadata,'version',missing)
    assert 'missing' in pf.dependency_check(tmp_path,'requirements-demo.txt').message


@pytest.mark.parametrize('code,raw,category', [(1,'connection https://user:PRIVATE@host','network'),(2,'403 PRIVATE','authorization'),(1,'Permission denied PRIVATE','permissions')])
def test_pip_install_failure_redacts_index(tmp_path,monkeypatch,code,raw,category):
    def run(cmd, **kwargs):
        if '-c' in cmd:
            return SimpleNamespace(returncode=0,stdout='[]')
        assert '--upgrade' not in cmd and '--only-binary=:all:' in cmd
        assert 'GEMINI_API_KEY' not in kwargs['env']
        return SimpleNamespace(returncode=code, stdout='',stderr=raw)
    monkeypatch.setattr(pf,'run',run)
    with pytest.raises(launcher.LaunchError) as err:
        launcher.install_dependencies(Path('python'),tmp_path,'requirements-demo.txt',{'GEMINI_API_KEY':'PRIVATE'})
    assert category in str(err.value) and 'PRIVATE' not in str(err.value)


def test_pip_offline_success(tmp_path,monkeypatch):
    (tmp_path/'wheelhouse').mkdir()
    def run(cmd, **kwargs):
        if '-c' in cmd:
            return SimpleNamespace(returncode=0,stdout='[["existing", "9.1"]]')
        assert Path(cmd[cmd.index('--constraint')+1]).read_text() == 'existing==9.1'
        assert '--no-index' in cmd and '--find-links' in cmd and '--upgrade' not in cmd
        return SimpleNamespace(returncode=0,stdout='',stderr='')
    monkeypatch.setattr(pf,'run',run)
    launcher.install_dependencies(Path('python'),tmp_path,'requirements-demo.txt',{})


@pytest.mark.parametrize('env', [{}, {'JOBINJA_API_TOKEN':'PRIVATE','JOBINJA_GEMINI_MODEL':'a','JOBINJA_OPENAI_MODEL':'b'}, {'JOBINJA_API_TOKEN':'PRIVATE','JOBINJA_GEMINI_CACHE_MAX_ENTRIES':'PRIVATE'}, {'JOBINJA_API_TOKEN':'PRIVATE','JOBINJA_EMPLOYER_CONTRACT':'a'}, {'JOBINJA_API_TOKEN':'PRIVATE','JOBINJA_WORKFLOW_STORE_NAME':'../secret.json'}])
def test_configuration_blocked_without_secret(env):
    checks = pf.configuration('real',env)
    assert any(c.blocking for c in checks)
    assert 'PRIVATE' not in str(checks)


def test_optional_and_demo_configuration(monkeypatch,tmp_path):
    monkeypatch.setenv('JOBINJA_API_TOKEN','PRIVATE')
    monkeypatch.setenv('GEMINI_API_KEY','PRIVATE')
    file=tmp_path/'.env';file.write_text('PRIVATE')
    env=launcher.clean_env('demo')
    assert not any('PRIVATE' in v for k,v in env.items() if k.startswith(('JOBINJA_','GEMINI_')))
    assert all(not c.blocking for c in pf.configuration('real',{'JOBINJA_API_TOKEN':'PRIVATE'}))
    assert pf.configuration('demo',{'JOBINJA_GEMINI_CACHE_MAX_ENTRIES':'PRIVATE'})[0].status == 'PASS'
    assert file.read_text() == 'PRIVATE'


def test_storage_private_and_preservation(tmp_path):
    checks=pf.storage_checks(tmp_path,'real',{})
    assert not any(c.blocking for c in checks)
    dest=tmp_path/'data/jobinja'; marker=dest/'applications.json'; marker.write_text('preserve')
    assert not any(c.blocking for c in pf.storage_checks(tmp_path,'real',{}))
    assert marker.read_text() == 'preserve'
    assert any(c.blocking for c in pf.storage_checks(tmp_path,'real',{'JOBINJA_DATA_DIR':str(tmp_path/'data/demo')}))
    assert not any(c.blocking for c in pf.storage_checks(tmp_path,'demo',{}))
    (tmp_path/'data/demo/applications.json').write_text('preserve')
    assert any(c.blocking for c in pf.storage_checks(tmp_path,'demo',{}))
    assert marker.read_text() == 'preserve'


def test_storage_permission_failure(tmp_path,monkeypatch):
    import jobinja.private_directory as private
    monkeypatch.setattr(private,'directory_writable',lambda _: False)
    assert any(c.blocking for c in pf.storage_checks(tmp_path,'real',{}))


def test_browser_modes_and_missing(monkeypatch,tmp_path):
    assert pf.browser_check('demo',{}).status == 'NOT_APPLICABLE'
    assert pf.browser_check('real',{'JOBINJA_EMPLOYER_CONTRACT':'contract','JOBINJA_BROWSER_CHANNEL':'unknown'}).blocking
    env={'JOBINJA_EMPLOYER_CONTRACT':'contract','JOBINJA_CHROMIUM':str(tmp_path/'missing')}
    check=pf.browser_check('real',env)
    assert check.blocking and 'playwright install chromium' in check.remediation


def test_browser_startup_mock(monkeypatch,tmp_path):
    import playwright.sync_api as api
    exe=tmp_path/'browser'; exe.touch(); exe.chmod(0o700)
    class Browser:
        def new_page(self): return SimpleNamespace(goto=lambda *a,**k:None)
        def close(self): pass
    cm=SimpleNamespace(chromium=SimpleNamespace(executable_path=str(exe),launch=lambda **kw:Browser()))
    from contextlib import nullcontext
    monkeypatch.setattr(api,'sync_playwright',lambda:nullcontext(cm))
    env={'JOBINJA_EMPLOYER_CONTRACT':'contract'}
    assert pf.browser_check('real',env).status == 'PASS'
    def fail(**kw): raise OSError('PRIVATE')
    cm.chromium.launch=fail
    assert pf.browser_check('real',env).blocking
    assert 'PRIVATE' not in str(pf.browser_check('real',env))


def test_port_conflict_does_not_close_owner():
    with socket.socket() as sock:
        sock.bind((pf.HOST,0));sock.listen()
        port=sock.getsockname()[1]
        assert pf.port_check(port).blocking
        assert sock.getsockname()[1] == port
    assert pf.port_check(port).status == 'PASS'


def test_duplicate_lock_and_release(tmp_path):
    with launcher.instance_lock(tmp_path):
        with pytest.raises(launcher.LaunchError):
            with launcher.instance_lock(tmp_path): pass
    with launcher.instance_lock(tmp_path): pass


def test_checkout_path_with_spaces_and_persian(tmp_path, monkeypatch):
    import shutil
    checkout=tmp_path/'JobInja پروژه آزمایشی'
    for name in ('scripts/local_launcher.py','scripts/local_preflight.py','scripts/check_demo_environment.py',
                 'requirements-demo.txt','requirements.txt','requirements-browser.txt','jobinja/__init__.py',
                 'jobinja/demo.py','jobinja/api.py','jobinja/templates/dashboard.html','jobinja/static/dashboard.js',
                 'jobinja/private_directory.py'):
        target=checkout/name; target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,target)
    proc=subprocess.run([sys.executable,str(checkout/'scripts/local_launcher.py'),'--check'],cwd=tmp_path,capture_output=True,timeout=30)
    assert proc.returncode != 0
    assert b'[PASS] project' in proc.stdout and b'Application startup was not attempted' in proc.stdout
    assert not (checkout/'.venv').exists()


@pytest.mark.parametrize('startup,state', [(True,'STARTUP_FAILED'),(False,'READY')])
def test_supervisor_failure_stops_exact_owned_child(monkeypatch,startup,state):
    import io
    calls=[]
    class Child:
        pid=12345
        returncode=8
        stdin=io.StringIO()
        stdout=io.StringIO(state+'\n')
        def poll(self): return 8 if startup else None
    class Job:
        name=None
        def close(self): calls.append('closed')
    child=Child()
    monkeypatch.setattr(launcher,'WindowsJob',Job)
    monkeypatch.setattr(launcher.subprocess,'Popen',lambda *a,**kw: child)
    monkeypatch.setattr(launcher,'stop_child',lambda c,j: calls.append(c))
    if not startup:
        class Response:
            status=200
            def __enter__(self): return self
            def __exit__(self,*_): pass
            def read(self): return b'{"status":"alive"}'
        monkeypatch.setattr(launcher,'build_opener',lambda *a:SimpleNamespace(open=lambda *a,**kw:Response()))
        values=iter([None,None,8]);child.poll=lambda:next(values,8)
        monkeypatch.setattr(launcher.time,'sleep',lambda _:None)
    with pytest.raises(launcher.LaunchError,match='startup failed' if startup else 'unexpectedly'):
        launcher.supervise(Path('python'),'demo',3000,{},lambda _:None)
    assert calls == [child]


def test_bind_and_port_policy():
    assert not pf.bind_check({}).blocking and pf.HOST == '127.0.0.1'
    for host in ('0.0.0.0', '::', '192.168.1.2', 'PRIVATE'):
        check = pf.bind_check({'JOBINJA_BIND_HOST':host})
        assert check.blocking and host not in str(check)
    for port in (-1, 0, 65536, '3000', None):
        assert pf.port_check(port).blocking


def test_pip_unavailable_and_interrupted_install(tmp_path, monkeypatch):
    monkeypatch.setattr(pf,'run',lambda *a,**kw: SimpleNamespace(returncode=1))
    with pytest.raises(launcher.LaunchError, match='Pip unavailable'):
        launcher.ensure_pip(Path('python'),tmp_path,{})
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(['PRIVATE'], 10)
    monkeypatch.setattr(pf,'run',timeout)
    with pytest.raises(launcher.LaunchError, match='timed out') as exc:
        launcher.install_dependencies(Path('python'),tmp_path,'requirements-demo.txt',{})
    assert 'PRIVATE' not in str(exc.value)


def test_dependency_conflict_cannot_trigger_automatic_downgrade(tmp_path, monkeypatch):
    (tmp_path/'requirements-demo.txt').write_text('Flask==3.1.3\n')
    monkeypatch.setattr(pf.metadata,'version',lambda _: '4.0')
    conflict=pf.dependency_check(tmp_path,'requirements-demo.txt')
    assert conflict.blocking and conflict.id == 'version_conflict'


def test_browser_permission_and_missing_playwright(monkeypatch, tmp_path):
    import builtins
    original = builtins.__import__
    def unavailable(name, *args, **kwargs):
        if name == 'playwright.sync_api':
            raise ImportError('PRIVATE')
        return original(name,*args,**kwargs)
    env={'JOBINJA_EMPLOYER_CONTRACT':'configured'}
    with monkeypatch.context() as m:
        m.setattr(builtins, '__import__', unavailable)
        check=pf.browser_check('real',env)
        assert check.blocking and 'Playwright' in check.message and 'PRIVATE' not in str(check)
    from contextlib import nullcontext
    import playwright.sync_api as api
    file=tmp_path/'chromium'; file.touch()
    monkeypatch.setattr(api,'sync_playwright',lambda:nullcontext(SimpleNamespace(chromium=SimpleNamespace(executable_path=str(file)))))
    monkeypatch.setattr(pf.os,'access',lambda *_:False)
    assert 'permission' in pf.browser_check('real',env).message


def test_unsafe_real_archive_and_empty_data_directory(tmp_path):
    assert pf.configuration('real',{'JOBINJA_API_TOKEN':'synthetic','JOBINJA_DATA_DIR':''})[0].blocking
    assert not any(c.blocking for c in pf.storage_checks(tmp_path,'real',{}))
    archive=tmp_path/'data/jobinja/resumes'
    archive.write_text('preserve')
    assert any(c.blocking for c in pf.storage_checks(tmp_path,'real',{}))
    assert archive.read_text()=='preserve'


def test_worker_start_timeout_cleans_up_only_owned_child(monkeypatch):
    import io
    calls=[]
    child=SimpleNamespace(pid=1234,stdin=io.StringIO(),stdout=io.StringIO())
    monkeypatch.setattr(launcher,'WindowsJob',lambda:SimpleNamespace(name=None))
    monkeypatch.setattr(launcher.subprocess,'Popen',lambda *a,**kw:child)
    monkeypatch.setattr(launcher,'stop_child',lambda c,j:calls.append(c))
    ticks=iter([0,61])
    monkeypatch.setattr(launcher.time,'monotonic',lambda:next(ticks,62))
    def empty(*args, **kwargs): raise launcher.queue.Empty()
    monkeypatch.setattr(launcher.queue.Queue,'get',empty)
    with pytest.raises(launcher.LaunchError,match='timed out'):
        launcher.supervise(Path('python'),'demo',3000,{},lambda _:None)
    assert calls==[child]


@pytest.mark.parametrize('bad_token', [' leading', 'trailing ', 'bad\r\nheader', 'bad\x7fvalue', 'توکن'])
def test_unusable_bearer_is_blocked_without_echo(bad_token):
    checks = pf.configuration('real', {'JOBINJA_API_TOKEN': bad_token})
    assert checks[0].blocking and bad_token not in repr(checks)


def test_demo_cannot_share_configured_real_tree(tmp_path, monkeypatch):
    import shutil
    checkout = tmp_path / 'پروژه local'
    for folder in ('scripts', 'jobinja'):
        shutil.copytree(ROOT / folder, checkout / folder, ignore=shutil.ignore_patterns('__pycache__'))
    for filename in ('requirements.txt', 'requirements-browser.txt', 'requirements-demo.txt'):
        shutil.copyfile(ROOT / filename, checkout / filename)
    for path in ('data/demo', 'data', 'data/demo/private', 'data/launcher'):
        env = dict(os.environ, JOBINJA_DATA_DIR=path, JOBINJA_API_TOKEN='synthetic-private')
        env.pop('JOBINJA_BIND_HOST', None)
        result = subprocess.run([sys.executable, '-I', str(checkout / 'scripts/local_launcher.py'), '--json'],
                                cwd=tmp_path, env=env, capture_output=True, timeout=30)
        assert result.returncode == 1 and b'synthetic-private' not in result.stdout + result.stderr
        assert b'overlap' in result.stdout and not (checkout / 'data').exists()


def test_windows_device_store_names():
    for name in ('NUL.json', 'COM1.extra.json', 'Lpt9.json', 'bad?.json', 'bad\nname.json'):
        assert pf.configuration('real', {'JOBINJA_API_TOKEN':'synthetic', 'JOBINJA_SCAN_STORE_NAME':name})[0].blocking


def _free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def _wait_for(predicate, seconds=20):
    import time
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.1)
    raise AssertionError('Timed out waiting for expected process state')


@pytest.mark.parametrize('fault', ['startup_crash', 'bad_health', 'bad_readiness', 'late_crash',
                                   'parent_loss', 'cold_parent_loss', 'timeout', 'interrupt'])
def test_live_supervisor_faults(tmp_path, fault):
    """Run the actual supervisor and worker in separate OS processes.

    A disposable Flask fixture controls failures without any launcher test switches.
    A second socket held throughout worker lifetime detects leaked workers even
    before the HTTP listener exists.
    """
    import shutil
    import signal
    from urllib.request import urlopen
    checkout = tmp_path / 'آزمایش runtime'
    shutil.copytree(ROOT / 'scripts', checkout / 'scripts', ignore=shutil.ignore_patterns('__pycache__'))
    package = checkout / 'jobinja'
    package.mkdir()
    (package / '__init__.py').touch()
    port, guard = _free_port(), _free_port()
    while guard == port:
        guard = _free_port()
    (package / 'demo.py').write_text(f'''
import os, socket, time, sys
from pathlib import Path
from flask import Flask
guard = socket.socket()
guard.bind(('127.0.0.1', {guard}))
guard.listen()
def create_demo_app(path):
    fault = {fault!r}
    assert 'synthetic-private' not in repr(sys.argv)
    Path('entered').touch()
    if fault == 'startup_crash':
        os._exit(7)
    if fault in ('timeout', 'cold_parent_loss', 'interrupt'):
        time.sleep(120)
    app = Flask(__name__)
    @app.get('/healthz')
    def health():
        return {{'status':'alive'}}, 503 if fault == 'bad_health' else 200
    @app.get('/api/readiness')
    def readiness():
        return {{'status':'ready'}}, 503 if fault == 'bad_readiness' else 200
    @app.get('/crash')
    def crash():
        os._exit(8)
    return app
''', encoding='utf-8')
    code = '''
import sys, os, signal
sys.path.insert(0,sys.argv[1])
import local_launcher as launcher
if os.name == 'nt':
    signal.signal(signal.SIGBREAK, signal.default_int_handler)
try:
    sys.exit(launcher.supervise(sys.executable, 'demo', int(sys.argv[2]),
                              launcher.clean_env('demo'), lambda msg: print(msg,flush=True)))
except launcher.LaunchError as error:
    print(error,flush=True)
    sys.exit(1)
'''
    options = dict(creationflags=subprocess.CREATE_NEW_PROCESS_GROUP) if os.name == 'nt' else dict(start_new_session=True)
    path = tmp_path / 'console'
    with path.open('wb') as output:
        proc = subprocess.Popen([sys.executable, '-I', '-c', code, str(checkout/'scripts'), str(port)],
                                cwd=tmp_path, stdout=output, stderr=subprocess.STDOUT,
                                env=dict(os.environ, JOBINJA_API_TOKEN='synthetic-private'), **options)
        try:
            _wait_for(lambda: (checkout / 'entered').exists())
            if fault in ('parent_loss','late_crash'):
                _wait_for(lambda: b'Application ready at' in path.read_bytes())
            if fault in ('cold_parent_loss','parent_loss'):
                proc.kill()
            elif fault == 'late_crash':
                with pytest.raises(OSError):
                    urlopen(f'http://127.0.0.1:{port}/crash', timeout=5)
            elif fault == 'interrupt':
                proc.send_signal(signal.CTRL_BREAK_EVENT if os.name == 'nt' else signal.SIGINT)
            proc.wait(timeout=90 if fault == 'timeout' else 25)
            log = path.read_bytes()
            assert b'synthetic-private' not in log and b'Traceback' not in log
            if fault in ('startup_crash','bad_health','bad_readiness','timeout','late_crash'):
                expected = {'startup_crash':b'startup failed', 'bad_health':b'health check failed',
                            'bad_readiness':b'readiness', 'timeout':b'timed out', 'late_crash':b'unexpectedly'}
                assert proc.returncode == 1 and expected[fault] in log
            if fault == 'interrupt':
                assert b'Stop requested' in log
            assert (b'Application ready at' in log) == (fault in ('parent_loss','late_crash'))
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=10)
        _wait_for(lambda: not pf.port_check(guard).blocking, seconds=18)
        _wait_for(lambda: not pf.port_check(port).blocking)


def test_real_worker_rejects_unreadable_snapshot_without_replacement(tmp_path):
    from jobinja.private_directory import private_directory
    dest = private_directory(tmp_path / 'synthetic')
    store = dest / 'applications.json'
    store.write_bytes(b'{"version":2,"records":[')
    before = store.stat()
    env = launcher.clean_env('demo')
    env.update(JOBINJA_DATA_DIR=str(dest), JOBINJA_API_TOKEN='synthetic-private')
    log = []
    with pytest.raises(launcher.LaunchError, match='readiness'):
        launcher.supervise(Path(sys.executable), 'real', _free_port(), env, log.append)
    assert 'synthetic-private' not in repr(log)
    assert not any('Application ready at' in line for line in log)
    assert store.read_bytes() == b'{"version":2,"records":['
    assert (store.stat().st_ino, store.stat().st_mtime_ns) == (before.st_ino, before.st_mtime_ns)
