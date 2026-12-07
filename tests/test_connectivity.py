import socket
from unittest.mock import Mock
from scripts import check_jobinja as check


def test_connect_rejection(monkeypatch):
    monkeypatch.setattr(check, "getproxies", lambda: {"https": "http://secret:private@proxy"})
    monkeypatch.setattr(check, "proxy_bypass", lambda host: False)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [1])
    monkeypatch.setattr(socket, "create_connection", Mock())
    monkeypatch.setattr(check.http, "HTTPResponse", Mock(return_value=Mock(status=403)))
    row = check.probe("panel.jobinja.ir")
    assert row["outcome"] == "proxy_rejected" and "status" not in row
    assert "secret" not in str(row) and "private" not in str(row)


def test_dns(monkeypatch):
    monkeypatch.setattr(check, "getproxies", lambda: {})
    monkeypatch.setattr(socket, "getaddrinfo", Mock(side_effect=socket.gaierror()))
    assert check.probe("jobinja.ir")["outcome"] == "dns_failure"
