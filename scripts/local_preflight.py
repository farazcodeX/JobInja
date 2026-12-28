"""Local startup checks only; no employer login, provider requests or production access."""
from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module, metadata
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile

from check_demo_environment import IMPORT_NAMES, pinned_requirements

TARGET = (3, 13)  # Existing README, requirements and both CI runners.
HOST = "127.0.0.1"
INSTALL_BROWSER = r'.venv\Scripts\python.exe -m playwright install chromium' if os.name == 'nt' else '.venv/bin/python -m playwright install chromium'


@dataclass(frozen=True)
class Check:
    id: str
    status: str
    message: str
    remediation: str = ""
    blocking: bool = False


def result(id, ok, message, remediation="", *, blocking=True):
    return Check(id, "PASS" if ok else "BLOCKED" if blocking else "WARNING", message,
                 "" if ok else remediation, not ok and blocking)


def project_check(root):
    needed = ('jobinja/__init__.py', 'requirements-demo.txt', 'requirements.txt',
              'requirements-browser.txt', 'scripts/check_demo_environment.py',
              'jobinja/templates/dashboard.html', 'jobinja/static/dashboard.js')
    missing = [name for name in needed if not (root / name).is_file()]
    return result('project', not missing, 'Complete JobInja checkout.' if not missing else
                  'Missing project files: ' + ', '.join(missing), 'Extract or clone the complete repository.')


def entry_check(root):
    return result('entrypoint', all((root / p).is_file() for p in ('jobinja/demo.py', 'jobinja/api.py')),
                  'Existing Flask application entry points checked.', 'Restore missing jobinja/demo.py or jobinja/api.py.')


def run(command, *, cwd=None, env=None, timeout=30):
    return subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True,
                          encoding='utf-8', errors='replace', timeout=timeout, check=False)


def probe_python(command):
    try:
        info = run([*command, '-I', '-c', 'import sys,json,platform;print(json.dumps([list(sys.version_info[:2]),sys.executable,sys.prefix,sys.base_prefix,platform.python_implementation()]))'])
        if info.returncode == 0:
            version, exe, prefix, base, implementation = json.loads(info.stdout)
            if isinstance(version, list) and len(version) == 2 and Path(exe).is_file():
                return tuple(version), Path(exe), Path(prefix), Path(base), implementation
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        pass
    return None


def detect_python(candidates=None):
    if candidates is None:
        candidates = ([['py', '-3.13']] if os.name == 'nt' else []) + [[sys.executable]]
        candidates += [[p] for name in ('python3.13', 'python3', 'python') if (p := shutil.which(name))]
    incompatible = False
    for command in candidates:
        info = probe_python(command)
        if info:
            version, exe, _, _, implementation = info
            if version == TARGET and implementation == 'CPython':
                return exe, result('python', True, 'CPython 3.13 detected.')
            incompatible = True
    return None, result('python', False, 'No compatible CPython 3.13 interpreter; ' +
                        ('unsupported version detected.' if incompatible else 'Python missing or executable failed.'),
                        'Install CPython 3.13 from python.org with venv and Windows launcher/PATH support.')


def venv_executable(root):
    return root / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')


def venv_check(root):
    folder = root / '.venv'
    exe = venv_executable(root)
    if not folder.exists() and not folder.is_symlink() and not folder.is_junction():
        return Check('venv', 'WARNING', 'Virtual environment absent.', 'Launcher can create .venv.')
    if folder.is_symlink() or folder.is_junction() or not (folder / 'pyvenv.cfg').is_file():
        info = None
    else:
        info = probe_python([str(exe)]) if exe.is_file() else None
    valid = bool(info and info[0] == TARGET and info[4] == 'CPython' and
                 info[2].resolve() == folder.resolve() and info[2].resolve() != info[3].resolve())
    return result('venv', valid, 'Project virtual environment verified.' if valid else 'Existing .venv is incomplete, redirected, or incompatible; preserved.',
                  'Close JobInja; rename the broken .venv yourself and rerun. Do not remove a working environment.')


def requirements_file(mode, env):
    return 'requirements-demo.txt' if mode == 'demo' else ('requirements-browser.txt' if env.get('JOBINJA_EMPLOYER_CONTRACT') else 'requirements.txt')


def requirements(root, filename):
    path = root / filename
    pins = pinned_requirements(path)
    for raw in path.read_text(encoding='utf-8').splitlines():
        if raw.strip().startswith('-r '):
            pins.extend(requirements(root, raw.strip()[3:].strip()))
    return pins


def dependency_check(root, filename):
    issues = []
    incompatible = []
    for package, expected in requirements(root, filename):
        try:
            if metadata.version(package) != expected:
                incompatible.append(package + '==' + expected)
                continue
            import_module(IMPORT_NAMES.get(package, package.replace('-', '_')))
        except metadata.PackageNotFoundError:
            issues.append(package + ' (missing)')
        except Exception:
            issues.append(package + ' (import failed)')
    if incompatible:
        return result('version_conflict', False, 'Installed versions differ from project pins: ' + ', '.join(incompatible),
                      'Existing packages preserved. Review the pins and explicitly install the matching requirements or use a clean checkout.')
    return result('dependencies', not issues, 'Exact runtime package pins and imports verified.' if not issues else
                  'Dependency issues: ' + ', '.join(issues), 'Install the existing pinned requirements; do not change versions.')


def configuration(mode, env):
    if mode == 'demo':
        return [result('configuration', True, 'Offline Demo Mode; external integrations ignored.')]
    errors = []
    if not env.get('JOBINJA_DATA_DIR', 'data/jobinja').strip():
        errors.append('JOBINJA_DATA_DIR cannot be blank')
    warnings = []
    token = env.get('JOBINJA_API_TOKEN', '')
    if token and not re.fullmatch(r'[!-~]+', token):
        errors.append('JOBINJA_API_TOKEN must contain only printable ASCII without spaces')
    if not token.strip():
        errors.append('JOBINJA_API_TOKEN is required')
    if env.get('JOBINJA_OPENAI_MODEL') and env.get('JOBINJA_GEMINI_MODEL'):
        errors.append('select at most one AI model')
    if env.get('JOBINJA_HR_APPROVAL_TOKEN') and env.get('JOBINJA_HR_APPROVAL_TOKEN') == env.get('JOBINJA_API_TOKEN'):
        errors.append('HR approval token must be separate')
    if env.get('JOBINJA_BROWSER_AI_AUTHORIZED', '0') not in ('0', '1'):
        errors.append('JOBINJA_BROWSER_AI_AUTHORIZED must be 0 or 1')
    try:
        if int(env.get('JOBINJA_GEMINI_CACHE_MAX_ENTRIES', '1000')) < 0:
            raise ValueError()
    except ValueError:
        errors.append('JOBINJA_GEMINI_CACHE_MAX_ENTRIES must be a nonnegative integer')
    if env.get('JOBINJA_EMPLOYER_CONTRACT') and (env.get('JOBINJA_MANIFEST') or not env.get('JOBINJA_BROWSER_STATE')):
        errors.append('employer contract requires browser state and no manifest')
    stores = [env.get('JOBINJA_SCAN_STORE_NAME', 'scans.json'), env.get('JOBINJA_WORKFLOW_STORE_NAME', 'workflow.json')]
    reserved = {'applications.json','jobs.json','rubric-revisions.json','demo-applications.json','demo-jobs.json','demo-scans.json','demo-workflow.json'}
    if stores[0].casefold() == stores[1].casefold() or any(not re.fullmatch(r'[^/\\:<>"|?*\x00-\x1f]+\.json', x)
            or re.match(r'(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9]) *\.', x) or x.casefold() in reserved for x in stores):
        errors.append('scan/workflow store names must be distinct local JSON filenames')
    if not env.get('JOBINJA_MANIFEST') and not env.get('JOBINJA_EMPLOYER_CONTRACT'):
        warnings.append('No collection source configured; manual intake/review only')
    for model, key in [('JOBINJA_GEMINI_MODEL','GEMINI_API_KEY'), ('JOBINJA_OPENAI_MODEL','OPENAI_API_KEY')]:
        if env.get(model) and not env.get(key, '').strip():
            warnings.append(key + ' missing; evaluation not ready')
    for name in ('JOBINJA_MANIFEST', 'JOBINJA_EMPLOYER_CONTRACT', 'JOBINJA_RUBRIC_APPROVALS'):
        if env.get(name) and not Path(env[name]).is_file():
            warnings.append(name + ' file unavailable')
    return [result('configuration', not errors, '; '.join(errors) if errors else 'Startup configuration valid.',
                   'Set valid operating-system environment variables; consult .env.example.'),
            result('optional_services', not warnings, '; '.join(warnings) if warnings else 'No missing configured optional settings.',
                   'Configure only authorized services; no external connectivity tested.', blocking=False)]


def data_path(root, mode, env):
    return root / 'data/demo' if mode == 'demo' else root / env.get('JOBINJA_DATA_DIR', 'data/jobinja')


def storage_layout(root, env):
    # Check before creating logs or dropping real settings from the demo environment.
    try:
        real = data_path(root, 'real', env).resolve()
        reserved = [(root / 'data' / name).resolve() for name in ('demo', 'launcher')]
        safe = all(real != path and real not in path.parents and path not in real.parents
                   for path in reserved)
    except (OSError, RuntimeError, ValueError):
        safe = False
    return result('layout', safe, 'Separate local storage paths.' if safe else
                  'Data paths overlap or cannot be resolved.', 'Keep real data separate from data/demo and data/launcher.')


def storage_checks(root, mode, env):
    from jobinja.private_directory import private_directory, directory_writable
    folder = data_path(root, mode, env)
    demo = (root / 'data/demo').resolve()
    real = (root / env.get('JOBINJA_DATA_DIR', 'data/jobinja')).resolve()
    checks = []
    try:
        if mode == 'real' and (real == demo or real in demo.parents or demo in real.parents):
            raise ValueError()
        if mode == 'demo':
            from jobinja.demo import _check_demo_directory
            try:
                _check_demo_directory(folder)
            except Exception:
                return [result('demo_fixtures', False, 'Demo directory contains unrecognized, unsafe or non-fixture data.',
                               'Preserve existing data. Choose a separate clean checkout/demo directory.')]
        dest = private_directory(folder)
        if mode == 'real' and any((dest / name).exists() for name in ('demo-applications.json', 'demo-jobs.json', 'demo-scans.json', 'demo-workflow.json')):
            raise ValueError()
        archive = dest / 'resumes'
        if archive.is_symlink() or archive.is_junction() or (archive.exists() and not directory_writable(archive)):
            raise PermissionError()
        if mode == 'real':
            for name in ('applications.json', 'jobs.json', 'report.xlsx', 'rubric-revisions.json',
                         env.get('JOBINJA_WORKFLOW_STORE_NAME', 'workflow.json'),
                         env.get('JOBINJA_SCAN_STORE_NAME', 'scans.json')):
                path = dest / name
                if path.is_symlink() or path.is_junction() or (path.exists() and
                        (not path.is_file() or not os.access(path, os.R_OK | os.W_OK))):
                    raise PermissionError()
        if not directory_writable(dest):
            raise PermissionError()
        with tempfile.TemporaryFile() as temp:
            temp.write(b'local startup probe')
        if mode == 'real' and env.get('JOBINJA_EMPLOYER_CONTRACT'):
            state = Path(env['JOBINJA_BROWSER_STATE']).resolve()
            if any(state == p or state in p.parents or p in state.parents for p in (dest, demo)):
                raise ValueError()
            if not directory_writable(private_directory(Path(env['JOBINJA_BROWSER_STATE']))):
                raise PermissionError()
        checks.append(result('storage', True, 'Private mode-specific data and temporary storage are writable.'))
    except (OSError, ValueError, RuntimeError):
        checks.append(result('storage', False, 'Storage is unavailable, unsafe, not private or overlaps another mode.',
                             'Check private directory permissions, free space and separate Demo/real directories. Preserve existing records.'))
    checks.append(Check('demo_fixtures', 'PASS' if mode == 'demo' and not checks[0].blocking else 'NOT_APPLICABLE',
                        'Existing demo fixture isolation checked.' if mode == 'demo' and not checks[0].blocking else 'Not checked.'))
    return checks


def browser_check(mode, env, *, launch=True):
    if mode == 'demo' or not env.get('JOBINJA_EMPLOYER_CONTRACT'):
        return Check('browser', 'NOT_APPLICABLE', 'Chromium is not required for this startup mode.')
    guidance = 'Run ' + INSTALL_BROWSER + ' (network and significant disk space required), or configure JOBINJA_BROWSER_CHANNEL (msedge/chrome) or JOBINJA_CHROMIUM.'
    channel, binary = env.get('JOBINJA_BROWSER_CHANNEL'), env.get('JOBINJA_CHROMIUM')
    if channel not in (None, '', 'msedge', 'chrome') or (channel and binary):
        return result('browser', False, 'Invalid browser selection.', guidance)
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            executable = Path(binary or pw.chromium.executable_path) if not channel else None
            if executable and not executable.is_file():
                return result('browser', False, 'Configured or bundled Chromium executable missing.', guidance)
            if executable and not os.access(executable, os.X_OK):
                return result('browser', False, 'Chromium executable permission denied.', guidance)
            if not launch:
                return Check('browser', 'WARNING', 'Browser startup not tested.', guidance)
            # Exercise the full browser selected by the collection worker, even in headless mode.
            safe_env = {k: v for k, v in os.environ.items()
                        if not k.startswith(('JOBINJA_', 'GEMINI_', 'OPENAI_'))}
            browser = pw.chromium.launch(headless=True, executable_path=str(executable) if executable else None,
                                         channel=channel or None, timeout=15000, env=safe_env)
            try:
                page = browser.new_page()
                page.goto('about:blank', timeout=5000)
            finally:
                browser.close()
    except PermissionError:
        return result('browser', False, 'Browser cache or executable permission denied.', guidance)
    except ImportError:
        return result('browser', False, 'Playwright is missing.', 'Install requirements-browser.txt; ' + guidance)
    except Exception:
        return result('browser', False, 'Chromium could not start locally.', guidance)
    return result('browser', True, 'Chromium started and closed a blank page; no employer connection.')


def bind_check(env):
    host = env.get('JOBINJA_BIND_HOST', HOST)
    return result('host', host in (HOST, 'localhost'), 'Local interface restricted to 127.0.0.1.',
                  'Unset JOBINJA_BIND_HOST or set it to 127.0.0.1 for local use.')


def port_check(port):
    if type(port) is not int or not 1 <= port <= 65535:
        return result('port', False, 'Invalid local port.', 'Choose --port between 1 and 65535.')
    try:
        with socket.socket() as sock:
            if os.name == 'nt':
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((HOST, port))
    except (OSError, OverflowError):
        return result('port', False, f'Loopback port {port} is unavailable.', 'Close the owning application or explicitly choose another --port; no process was terminated.')
    return result('port', True, f'Loopback port {port} is available.')
