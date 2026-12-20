from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_windows_launcher_validates_python_dependencies_and_starts_demo():
    script = (ROOT / "start.bat").read_text(encoding="utf-8")
    assert "where py" in script
    assert "py -3.13 -c" in script
    assert '".venv\\Scripts\\python.exe"' in script
    assert "scripts\\check_demo_environment.py" in script
    assert "--no-index --find-links wheelhouse" in script
    assert "call \".venv\\Scripts\\activate.bat\"" in script
    assert "python -m jobinja.demo --serve --output-dir \"data\\demo\" --port 3000" in script
    assert "netstat -ano -p tcp" in script


def test_posix_launcher_validates_dependencies_and_uses_loopback_demo_server():
    script = (ROOT / "start.sh").read_text(encoding="utf-8")
    assert 'PYTHON_BIN="${PYTHON_BIN:-python3.13}"' in script
    assert 'bind(("127.0.0.1", 3000))' in script
    assert "scripts/check_demo_environment.py" in script
    assert "--no-index --find-links wheelhouse" in script
    assert "exec .venv/bin/python -m jobinja.demo --serve --output-dir data/demo --port 3000" in script


def test_demo_dependency_manifest_keeps_exact_runtime_pins():
    requirements = (ROOT / "requirements-demo.txt").read_text(encoding="utf-8").splitlines()
    assert requirements == [
        "Flask==3.1.3",
        "Werkzeug==3.1.9",
        "pydantic==2.14.4",
        "PyMuPDF==1.26.7",
        "lxml==6.2.1",
        "python-docx==1.2.0",
        "openpyxl==3.1.5",
    ]
