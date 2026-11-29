#!/usr/bin/env python3
"""Tiny HTTP proxy that runs on the Windows PC so EC2's Docker music player
can reach YouTube from a residential IP (EC2 datacenter IPs get bot-checked).

Supports CONNECT (HTTPS) and absolute-form HTTP GET/POST. Listens on loopback
only; exposed to EC2 over an SSH reverse tunnel.
"""
from __future__ import annotations

import socket
import threading

HOST = "127.0.0.1"
PORT = 8899


def handle(conn: socket.socket):
    try:
        conn.settimeout(30)
        head = b""
        while b"\r\n\r\n" not in head and len(head) < 16384:
            chunk = conn.recv(4096)
            if not chunk:
                return
            head += chunk
        lines = head.decode("utf-8", errors="replace").split("\r\n")
        request = lines[0] if lines else ""
        parts = request.split()
        if len(parts) < 2:
            return
        method, target = parts[0], parts[1]
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                key, value = line.split(":", 1)
                headers[key.strip().lower()] = value.strip()

        if method.upper() == "CONNECT":
            host, _, port = target.partition(":")
            port = int(port or 443)
            upstream = socket.create_connection((host, port), timeout=15)
            conn.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            # forward any bytes already captured after the header
            rest = head.split(b"\r\n\r\n", 1)[1] if b"\r\n\r\n" in head else b""
            if rest:
                upstream.sendall(rest)

            def pump(src, dst):
                try:
                    while True:
                        data = src.recv(65536)
                        if not data:
                            break
                        dst.sendall(data)
                except OSError:
                    pass
                finally:
                    try:
                        dst.shutdown(socket.SHUT_WR)
                    except OSError:
                        pass

            t = threading.Thread(target=pump, args=(upstream, conn), daemon=True)
            t.start()
            pump(conn, upstream)
            upstream.close()
            return

        # absolute-form HTTP request
        from urllib.parse import urlparse
        parsed = urlparse(target)
        host = parsed.hostname
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        upstream = socket.create_connection((host, port), timeout=15)
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        out = f"{method} {path} HTTP/1.1\r\nHost: {host}\r\n"
        for key, value in headers.items():
            if key in {"proxy-authorization", "connection", "proxy-connection"}:
                continue
            out += f"{key}: {value}\r\n"
        out += "Connection: close\r\n\r\n"
        upstream.sendall(out.encode())
        rest = head.split(b"\r\n\r\n", 1)[1] if b"\r\n\r\n" in head else b""
        if rest:
            upstream.sendall(rest)
        while True:
            data = upstream.recv(65536)
            if not data:
                break
            conn.sendall(data)
        upstream.close()
    except Exception as exc:
        try:
            conn.sendall(f"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n".encode())
        except OSError:
            pass
    finally:
        try:
            conn.close()
        except OSError:
            pass


def main():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    server.listen(64)
    print(f"residential YouTube proxy on {HOST}:{PORT}")
    while True:
        client, _ = server.accept()
        threading.Thread(target=handle, args=(client,), daemon=True).start()


if __name__ == "__main__":
    main()
