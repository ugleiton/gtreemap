"""Repasse da porta do retorno do login, usado no Docker."""
import socket
import threading

RCLONE_CALLBACK = ("127.0.0.1", 53682)
NO_LOGIN_RESPONSE = (
    "HTTP/1.0 503 Service Unavailable\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n"
    "Nenhuma conexão com o Google em andamento. Volte ao gtreemap e clique em Conectar."
).encode()


def _pipe(a: socket.socket, b: socket.socket) -> None:
    try:
        while True:
            data = a.recv(65536)
            if not data:
                break
            b.sendall(data)
    except OSError:
        pass
    finally:
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def run_auth_proxy(port: int) -> None:
    """Repassa conexões de 0.0.0.0:port para o callback do rclone em 127.0.0.1:53682.

    O rclone só escuta no loopback do contêiner; o Docker publica esta porta
    como 127.0.0.1:53682 no computador, que é para onde o Google redireciona.
    """
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", port))
    srv.listen(16)
    while True:
        client, _ = srv.accept()
        try:
            upstream = socket.create_connection(RCLONE_CALLBACK, timeout=5)
            upstream.settimeout(None)
        except OSError:
            client.sendall(NO_LOGIN_RESPONSE)
            client.close()
            continue
        threading.Thread(target=_pipe, args=(client, upstream), daemon=True).start()
        threading.Thread(target=_pipe, args=(upstream, client), daemon=True).start()


def start_auth_proxy(port: int) -> None:
    threading.Thread(target=run_auth_proxy, args=(port,), daemon=True).start()
