"""Standard-library connectivity probe. JSON on stdout, summary on stderr."""
import http.client as http
import json
import socket
import ssl
import sys
from urllib.parse import urlsplit
from urllib.request import getproxies, proxy_bypass


def probe(host):
    proxies = getproxies()
    proxy = proxies.get("https") if not proxy_bypass(host) else None
    result = dict(host=host, proxy_keys=sorted(k for k in proxies if k in
                  ("http", "https", "all", "no")), route="proxy" if proxy else "direct",
                  phase="configuration")
    sock = None
    try:
        peer, port = host, 443
        if proxy:
            parsed = urlsplit(proxy)
            if parsed.scheme != "http" or not parsed.hostname:
                return dict(result, outcome="unsupported_proxy")
            peer, port = parsed.hostname, parsed.port or 80
            result["proxy_credentials_omitted"] = parsed.username is not None
        result["phase"] = "dns"
        result["peer_addresses"] = len(socket.getaddrinfo(peer, port, type=socket.SOCK_STREAM))
        result["phase"] = "tcp"
        sock = socket.create_connection((peer, port), timeout=7)
        if proxy:
            result["phase"] = "connect"
            sock.sendall(f"CONNECT {host}:443 HTTP/1.1\r\nHost: {host}:443\r\n\r\n".encode())
            reply = http.HTTPResponse(sock)
            reply.begin()
            result["connect_status"] = reply.status
            reply.close()
            if reply.status != 200:
                return dict(result, outcome="proxy_rejected")
        result["phase"] = "tls"
        sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
        result["tls"] = sock.version()
        result["phase"] = "https"
        sock.sendall(f"GET / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode())
        reply = http.HTTPResponse(sock)
        reply.begin()
        result["status"] = reply.status
        mime = reply.getheader("Content-Type", "").partition(";")[0].lower()
        result["headers"] = {"content-type": mime if mime in
                             ("text/html", "application/json", "text/plain") else "other",
                             "redirect_present": bool(reply.getheader("Location"))}
        reply.close()
        result["outcome"] = "https_response" if 200 <= reply.status < 400 else "https_rejection"
    except socket.gaierror:
        result["outcome"] = "dns_failure"
    except TimeoutError:
        result["outcome"] = "timeout"
    except ssl.SSLError:
        result["outcome"] = "tls_failure"
    except (OSError, ValueError, http.HTTPException):
        result["outcome"] = "connection_failure"
    finally:
        if sock:
            sock.close()
    return result


if __name__ == "__main__":
    rows = [probe(host) for host in ("panel.jobinja.ir", "jobinja.ir")]
    print(json.dumps(rows))
    for row in rows:
        print(row["host"], row["route"], row["phase"], row["outcome"],
              row.get("status", row.get("connect_status", "")), file=sys.stderr)
    sys.exit(int(any(row["outcome"] != "https_response" for row in rows)))
