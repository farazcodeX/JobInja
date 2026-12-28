"""Windows-first JobInja local launcher; stdlib bootstrap, existing Flask factories."""
from __future__ import annotations

import argparse
from contextlib import contextmanager, redirect_stdout, redirect_stderr
from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import queue
import re
import tempfile
import signal
import shutil
import subprocess
import sys
import threading
import time
import uuid
from urllib.request import build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT))
try:
    import local_preflight as pf
except (ImportError, SyntaxError):
    print('Incomplete JobInja checkout. Restore scripts/local_preflight.py and scripts/check_demo_environment.py. Startup was not attempted.')
    raise SystemExit(1) from None


class LaunchError(Exception):
    pass


@contextmanager
def instance_lock(root):
    """OS releases this exclusive lock on process exit; never remove a live lock file."""
    path = root / '.jobinja-launcher.lock'
    if path.is_symlink() or path.is_junction():
        raise LaunchError('Launcher lock path is redirected; startup blocked.')
    with os.fdopen(os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600), 'r+b') as handle:
        try:
            if os.name == 'nt':
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise LaunchError('Another launcher is active for this checkout, or lock unavailable. Stop it and retry.') from None
        yield


def clean_env(mode):
    env = {k: v for k, v in os.environ.items() if not k.startswith(('PYTHON', 'FLASK_'))}
    if mode == 'demo':
        # Never pass live credentials, paths, or provider authorization to Demo Mode.
        env = {k: v for k, v in env.items() if not k.startswith(('JOBINJA_', 'GEMINI_', 'OPENAI_'))}
    env['FLASK_SKIP_DOTENV'] = '1'
    return env


def pip_env(env):
    return {k: v for k, v in env.items() if not k.startswith(('JOBINJA_', 'GEMINI_', 'OPENAI_'))}


def pip_error(output):
    """Fixed categories only: package-manager output can embed private index URLs/tokens."""
    text = output.lower()
    if any(w in text for w in ('connection', 'timed out', 'timeout', 'proxy', 'temporary failure', 'certificate', 'network', 'ssl')):
        return 'network, TLS or package-index connectivity failure'
    if 'resolutionimpossible' in text or 'conflicting dependencies' in text:
        return 'existing package conflicts with required pins. Review versions before manual repair'
    if any(w in text for w in ('401', '403', '404', 'no matching distribution', 'could not find a version')):
        return 'package-index authorization, missing package or incompatible wheel'
    if any(w in text for w in ('permission denied', 'access is denied', 'no space left')):
        return 'installation permissions or disk space failure'
    return 'package manager failed (check exact pins, wheelhouse and index configuration)'


# pip --version prints its installation path. Redirected Windows output may
# use a legacy code page, so match the UTF-8 decoder even in isolated mode.
def create_environment(exe, root, env):
    command = [str(exe), '-I', '-X', 'utf8', '-m', 'venv']
    if pf.run([str(exe), '-I', '-c', 'import ensurepip'], env=pip_env(env)).returncode:
        command.append('--without-pip')
    created = pf.run([*command, str(root/'.venv')], cwd=root, env=pip_env(env), timeout=180)
    if created.returncode:
        raise LaunchError(f'Virtual environment creation failed (exit {created.returncode}); partial .venv preserved. Install Python venv/ensurepip support and rename the incomplete environment before retrying.')


def ensure_pip(python, root, env):
    if pf.run([str(python), '-I', '-X', 'utf8', '-m', 'pip', '--version'], env=pip_env(env)).returncode == 0:
        return
    if pf.run([str(python), '-I', '-X', 'utf8', '-m', 'ensurepip', '--default-pip'], cwd=root, env=pip_env(env), timeout=120).returncode == 0:
        return
    # Preserve the existing Linux offline bootstrap capability. No unpinned network bootstrap.
    if (root/'wheelhouse').is_dir():
        for candidate in dict.fromkeys(filter(None, (sys.executable, shutil.which('python3'), shutil.which('python')))):
            if pf.run([candidate, '-I', '-X', 'utf8', '-m', 'pip', '--version'], env=pip_env(env)).returncode == 0:
                install = pf.run([candidate, '-I', '-X', 'utf8', '-m', 'pip', '--python', str(python), 'install', '--no-index',
                                  '--find-links', str(root/'wheelhouse'), 'pip'], cwd=root, env=pip_env(env), timeout=120)
                if install.returncode == 0 and pf.run([str(python), '-I', '-X', 'utf8', '-m', 'pip', '--version'], env=pip_env(env)).returncode == 0:
                    return
                raise LaunchError(f'Offline pip bootstrap failed (exit {install.returncode}); environment preserved.')
    raise LaunchError('Pip unavailable in .venv; install Python venv/ensurepip support or provide the complete offline wheelhouse.')


def protected_install(command, python, root, env):
    # Limit pip to adding missing distributions. A resolver conflict requires explicit repair.
    inventory = pf.run([str(python), '-I', '-c',
                        'import importlib.metadata as m,json;print(json.dumps([(d.name,d.version) for d in m.distributions()]))'],
                       cwd=root, env=pip_env(env))
    try:
        packages = json.loads(inventory.stdout)
        if inventory.returncode or not isinstance(packages, list):
            raise ValueError()
        pins = []
        for name, version in packages:
            if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', name) or not re.fullmatch(r'[A-Za-z0-9_.+!-]+', version):
                raise ValueError()
            pins.append(f'{name}=={version}')
    except (TypeError, ValueError):
        raise LaunchError('Installed package inventory could not be verified. Repair .venv before installing.') from None
    with tempfile.TemporaryDirectory() as scratch:
        constraints = Path(scratch) / 'installed.txt'
        constraints.write_text('\n'.join(pins), encoding='utf-8')
        return pf.run([*command, '--constraint', str(constraints)], cwd=root, env=pip_env(env), timeout=600)


def install_dependencies(python, root, filename, env):
    command = [str(python), '-I', '-X', 'utf8', '-m', 'pip', '--disable-pip-version-check', '--no-input', 'install',
               '--only-binary=:all:', '--retries', '1', '--timeout', '20']
    if (root / 'wheelhouse').is_dir():
        command += ['--no-index', '--find-links', str(root / 'wheelhouse')]
    command += ['-r', filename]
    try:
        completed = protected_install(command, python, root, env)
    except (OSError, subprocess.SubprocessError):
        raise LaunchError('Dependency installation could not execute or timed out; existing .venv preserved.') from None
    if completed.returncode:
        raise LaunchError(f'Pip exit {completed.returncode}: {pip_error(completed.stdout + completed.stderr)}. Existing .venv preserved; retry after correction.')


def check_worker(python, args, env):
    try:
        proc = pf.run([str(python), '-I', str(ROOT / 'scripts/local_launcher.py'), *args], cwd=ROOT, env=env, timeout=60)
        if proc.returncode == 0:
            return [pf.Check(**row) for row in json.loads(proc.stdout)]
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        pass
    return [pf.result('preflight', False, 'Dependency or local runtime probe failed.', 'Check the environment and local permissions.')]


def internal_checks(mode, stage):
    # Only emit known structured records, never arbitrary third-party diagnostics.
    output = sys.stdout
    with open(os.devnull, 'w') as discard, redirect_stdout(discard), redirect_stderr(discard):
        try:
            if stage == 'dependencies':
                pip_ok = pf.run([sys.executable, '-I', '-X', 'utf8', '-m', 'pip', '--version'], env=pip_env(os.environ)).returncode == 0
                checks = [pf.result('pip', pip_ok, 'Virtual environment pip verified.' if pip_ok else 'Virtual environment pip unavailable.',
                                    'Run normal startup for pip recovery or repair CPython venv support.'),
                          pf.dependency_check(ROOT, pf.requirements_file(mode, os.environ))]
                if not any(row.blocking for row in checks):
                    p = pf.run([sys.executable, '-I', '-X', 'utf8', '-m', 'pip', 'check'], env=pip_env(os.environ))
                    if p.returncode:
                        checks = [pf.result('inconsistent_environment', False, 'Pip check found inconsistent installed packages.', 'Repair the pinned environment; do not upgrade unrelated packages.')]
            else:
                checks = pf.storage_checks(ROOT, mode, os.environ)
                if not any(row.blocking for row in checks):
                    checks.append(pf.browser_check(mode, os.environ))
                try:
                    from jobinja.api import create_app
                    from jobinja.demo import create_demo_app
                    checks.append(pf.result('entrypoint_import', callable(create_app) and callable(create_demo_app), 'Flask factory imports verified.', 'Repair required runtime packages.'))
                except Exception:
                    checks.append(pf.result('entrypoint_import', False, 'Flask application import failed.', 'Repair required runtime packages.'))
        except Exception:
            checks = [pf.result('preflight', False, 'Local runtime probe failed.', 'Check the pinned environment and private storage.')]
    print(json.dumps([asdict(x) for x in checks]), file=output, flush=True)
    return 0


class WindowsJob:
    """Owned process tree: kernel closes it if launcher exits or console is closed."""
    def __init__(self):
        self.handle = None
        self.name = None
        if os.name != 'nt':
            return
        import ctypes as c
        from ctypes import wintypes as w
        class Basic(c.Structure):
            _fields_ = [('PerProcessUserTimeLimit', c.c_longlong), ('PerJobUserTimeLimit', c.c_longlong),
                        ('LimitFlags', w.DWORD), ('MinimumWorkingSetSize', c.c_size_t), ('MaximumWorkingSetSize', c.c_size_t),
                        ('ActiveProcessLimit', w.DWORD), ('Affinity', c.c_size_t), ('PriorityClass', w.DWORD), ('SchedulingClass', w.DWORD)]
        class Io(c.Structure):
            _fields_ = [(name, c.c_ulonglong) for name in ('ReadOperationCount','WriteOperationCount','OtherOperationCount','ReadTransferCount','WriteTransferCount','OtherTransferCount')]
        class Extended(c.Structure):
            _fields_ = [('BasicLimitInformation', Basic), ('IoInfo', Io), ('ProcessMemoryLimit', c.c_size_t),
                        ('JobMemoryLimit', c.c_size_t), ('PeakProcessMemoryUsed', c.c_size_t), ('PeakJobMemoryUsed', c.c_size_t)]
        self.kernel = c.WinDLL('kernel32', use_last_error=True)
        self.kernel.CreateJobObjectW.argtypes = [c.c_void_p, w.LPCWSTR]
        self.kernel.CreateJobObjectW.restype = w.HANDLE
        self.kernel.SetInformationJobObject.argtypes = [w.HANDLE, c.c_int, c.c_void_p, w.DWORD]
        self.kernel.SetInformationJobObject.restype = w.BOOL
        self.kernel.CloseHandle.argtypes = [w.HANDLE]
        self.name = 'Local\\JobInja-' + uuid.uuid4().hex
        self.handle = self.kernel.CreateJobObjectW(None, self.name)
        limits = Extended()
        limits.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not self.handle or not self.kernel.SetInformationJobObject(self.handle, 9, c.byref(limits), c.sizeof(limits)):
            self.close()
            raise LaunchError('Windows process ownership could not be established; startup blocked.')

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None

    @staticmethod
    def attach(name):
        if os.name != 'nt':
            return True
        import ctypes as c
        from ctypes import wintypes as w
        kernel = c.WinDLL('kernel32', use_last_error=True)
        kernel.OpenJobObjectW.argtypes = [w.DWORD, w.BOOL, w.LPCWSTR]
        kernel.OpenJobObjectW.restype = w.HANDLE
        kernel.GetCurrentProcess.restype = w.HANDLE
        kernel.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
        kernel.AssignProcessToJobObject.restype = w.BOOL
        kernel.CloseHandle.argtypes = [w.HANDLE]
        handle = kernel.OpenJobObjectW(1, False, name) if name else None
        if not handle:
            return False
        try:
            return bool(kernel.AssignProcessToJobObject(handle, kernel.GetCurrentProcess()))
        finally:
            kernel.CloseHandle(handle)


def serve_worker(mode, port):
    """Use the existing factory and Flask's Werkzeug server, not a second application.

    EOF on the parent-owned control pipe requests shutdown even after parent loss.
    """
    output = sys.stdout
    # No raw access logs/tracebacks: applicant URLs and provider errors can be private.
    with open(os.devnull, 'w') as discard, redirect_stdout(discard), redirect_stderr(discard):
        server = None
        try:
            start = sys.stdin.readline().rstrip('\n')
            if not start or not WindowsJob.attach(start if os.name == 'nt' else None):
                print('OWNERSHIP_FAILED', file=output, flush=True)
                return 1
            # Start observing EOF before imports or factory initialization can stall.
            serving = threading.Event()
            def stop_when_parent_closes():
                sys.stdin.read()
                if not serving.wait(10):
                    os._exit(1)  # No listener loop to shut down, and no supervisor remains.
                server.shutdown()
            threading.Thread(target=stop_when_parent_closes, daemon=True).start()
            from werkzeug.serving import make_server
            if mode == 'demo':
                from jobinja.demo import create_demo_app
                app = create_demo_app(pf.data_path(ROOT, mode, os.environ))
            else:
                from jobinja.api import create_app
                app = create_app()
            app.config['DEBUG'] = False
            # Probe protected storage in-process so a token never goes on the wire.
            headers = {'Authorization': 'Bearer ' + os.environ['JOBINJA_API_TOKEN']} if mode == 'real' else {}
            probe = app.test_client().get('/api/readiness', headers=headers)
            if probe.status_code != 200 or probe.get_json(silent=True) != {'status': 'ready'}:
                print('NOT_READY', file=output, flush=True)
                return 1
            server = make_server(pf.HOST, port, app, threaded=True)
            server.daemon_threads = False  # Drain in-flight HTTP handlers on close, within supervisor timeout.
            serving.set()
            print('READY', file=output, flush=True)
            server.serve_forever()
            return 0
        except (Exception, SystemExit):
            print('STARTUP_FAILED', file=output, flush=True)
            return 1
        finally:
            if server:
                server.server_close()


def stop_child(child, job):
    forced = False
    if child.stdin and not child.stdin.closed:
        try:
            child.stdin.close()
        except OSError:
            pass
    try:
        child.wait(timeout=12)
    except subprocess.TimeoutExpired:
        forced = True
        if os.name == 'nt':
            job.close()  # Only the owned worker tree.
            if child.poll() is None:
                child.terminate()  # Exact Popen handle, including venv redirector.
        else:
            try:
                os.killpg(child.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            if os.name == 'nt':
                child.kill()
            else:
                os.killpg(child.pid, signal.SIGKILL)
            child.wait(timeout=5)
    finally:
        job.close()
        if child.stdout:
            child.stdout.close()
        if os.name != 'nt':
            # Clean up only remaining descendants in the session we started.
            try:
                os.killpg(child.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
    return not forced and child.returncode == 0


def supervise(python, mode, port, env, log):
    job = WindowsJob()
    child = None
    graceful = True
    try:
        options = {'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == 'nt' else {'start_new_session': True}
        child = subprocess.Popen([str(python), '-I', str(ROOT/'scripts/local_launcher.py'), '--mode', mode, '--port', str(port), '--internal', 'serve'],
                                 cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 text=True, encoding='utf-8', **options)
        child.stdin.write((job.name or 'start') + '\n')
        child.stdin.flush()
        messages = queue.Queue()
        threading.Thread(target=lambda: messages.put(child.stdout.readline().strip()), daemon=True).start()
        try:
            # Short waits keep Ctrl+C responsive on Windows during cold startup.
            deadline = time.monotonic() + 60
            while True:
                try:
                    state = messages.get(timeout=.25)
                    break
                except queue.Empty:
                    if time.monotonic() >= deadline:
                        raise
        except queue.Empty:
            raise LaunchError('Application startup timed out; owned process will stop.') from None
        if state == 'NOT_READY':
            raise LaunchError('Application readiness failed. Check stored records and storage permissions before retrying.')
        if state != 'READY' or child.poll() is not None:
            raise LaunchError('Application startup failed (configuration, private storage, port race or process ownership).')
        url = f'http://{pf.HOST}:{port}'
        opener = build_opener(ProxyHandler({}))
        try:
            with opener.open(url + '/healthz', timeout=5) as response:
                if response.status != 200 or json.load(response) != {'status': 'alive'}:
                    raise ValueError()
        except (OSError, ValueError):
            raise LaunchError('Application health check failed after bind; owned process will stop.') from None
        log(f'Application ready at {url} (PID {child.pid}); press Ctrl+C to stop.')
        while child.poll() is None:
            time.sleep(.25)
        raise LaunchError(f'Application exited unexpectedly (exit {child.returncode}).')
    except KeyboardInterrupt:
        log('Stop requested; waiting for owned application shutdown.')
    finally:
        if child is not None:
            graceful = stop_child(child, job)
            log('Owned application stopped.' if graceful else 'Owned application exited abnormally or required forced shutdown. Check interrupted work before retrying.')
        else:
            job.close()
    return 0 if graceful else 1


class SafeParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally echoes arbitrary command-line values into diagnostics.
        self.exit(2, 'Invalid local launcher arguments. Use --help. Startup was not attempted.\n')


def main():
    parser = SafeParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--mode', choices=('demo','real'), default='demo')
    parser.add_argument('--port', type=int, default=3000)
    parser.add_argument('--check', action='store_true', help='Preflight only; do not create venv, install or start.')
    parser.add_argument('--json', action='store_true', help='Print structured preflight JSON (implies --check).')
    parser.add_argument('--no-install', action='store_true', help='Do not install missing dependencies.')
    parser.add_argument('--internal', choices=('dependencies','runtime','serve'), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.json:
        args.check = True
    if args.internal and not 1 <= args.port <= 65535:
        parser.error('port')
    if args.internal:
        return serve_worker(args.mode, args.port) if args.internal == 'serve' else internal_checks(args.mode, args.internal)
    os.chdir(ROOT)
    if os.name != 'nt':
        os.umask(0o077)
    def interrupt(*_):
        raise KeyboardInterrupt()
    signal.signal(signal.SIGTERM, interrupt)
    if os.name == 'nt':
        signal.signal(signal.SIGBREAK, interrupt)
    env = clean_env(args.mode)
    log_path = None
    attempted = False
    records = []
    def log(message):
        if not args.json:
            print(message, flush=True)
        if log_path:
            try:
                with log_path.open('a', encoding='utf-8') as stream:
                    stream.write(datetime.now(timezone.utc).isoformat() + ' ' + message + '\n')
            except OSError:
                if not args.json:
                    print('Diagnostic log unavailable; console output retained.', flush=True)
    def show(checks):
        for item in checks:
            records.append(item)
            log(f'[{item.status}] {item.id}: {item.message}' + (f' - {item.remediation}' if item.remediation else ''))
        if any(c.blocking for c in checks):
            raise LaunchError('Preflight blocked startup; correct the checks above.')
    try:
        show([pf.project_check(ROOT), pf.entry_check(ROOT), pf.bind_check(os.environ), pf.storage_layout(ROOT, os.environ), *pf.configuration(args.mode, env), pf.port_check(args.port)])
        with instance_lock(ROOT):
            # Persist fixed, sanitized diagnostics even when subsequent preflight fails.
            from jobinja.private_directory import private_directory
            from tempfile import NamedTemporaryFile
            try:
                folder = private_directory(ROOT / 'data/launcher')
                with NamedTemporaryFile(prefix='startup-', suffix='.log', dir=folder, delete=False) as stream:
                    log_path = Path(stream.name)
                log('Diagnostic log in data/launcher/.')
            except (OSError, ValueError, RuntimeError):
                log('Cannot create private diagnostic log; console output retained.')
            exe, python_check = pf.detect_python()
            show([python_check])
            venv_check = pf.venv_check(ROOT)
            show([venv_check])
            if venv_check.status == 'WARNING':
                if args.check:
                    raise LaunchError('Virtual environment is absent; run the launcher normally to create it.')
                log('Creating local .venv (existing data untouched).')
                create_environment(exe, ROOT, env)
                show([pf.venv_check(ROOT)])
            python = pf.venv_executable(ROOT)
            dependency_args = ['--mode', args.mode, '--internal', 'dependencies']
            checks = check_worker(python, dependency_args, env)
            if (any(c.blocking for c in checks) and not (args.check or args.no_install)
                    and all(c.id in ('pip', 'dependencies') for c in checks)):
                for check in checks:
                    log(check.message)
                log('Installing existing exact requirements; this can take a few minutes.')
                ensure_pip(python, ROOT, env)
                if any(c.id == 'dependencies' and c.blocking for c in checks):
                    install_dependencies(python, ROOT, pf.requirements_file(args.mode, env), env)
                checks = check_worker(python, dependency_args, env)
            show(checks)
            show(check_worker(python, ['--mode', args.mode, '--internal', 'runtime'], env))
            log('Preflight passed.')
            if args.check:
                log('Preflight only; application startup was not attempted.')
                return 0
            # Recheck just before binding; actual server bind is authoritative.
            show([pf.port_check(args.port)])
            attempted = True
            return supervise(python, args.mode, args.port, env, log)
    except KeyboardInterrupt:
        log('Cancelled; application startup was ' + ('attempted.' if attempted else 'not attempted.'))
        return 130
    except (LaunchError, OSError, subprocess.SubprocessError) as error:
        message = str(error) if isinstance(error, LaunchError) else 'Local filesystem or subprocess operation failed; check permissions and Python installation.'
        if not any(row.blocking for row in records):
            records.append(pf.result('launcher', False, message, 'Correct the reported problem before retrying.'))
        log(message)
        log('Application startup was ' + ('attempted.' if attempted else 'not attempted.'))
        return 1
    finally:
        if args.json:
            print(json.dumps({'mode': args.mode, 'startup_attempted': attempted,
                              'checks': [asdict(c) for c in records]}))


if __name__ == '__main__':
    raise SystemExit(main())
