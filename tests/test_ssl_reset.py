"""Distinguish a TLS 1.3 rejection alert from an abortive TCP close."""
import errno
import socket
import ssl
import struct
import tempfile
import threading

from ssl_certs import gen_certs


def reject(listener, context, errors, abort):
    with listener.accept()[0] as peer:
        if abort:
            # Do not rely on unread handshake records causing a TCP reset.
            peer.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER,
                            struct.pack("ii", 1, 0))
        peer.settimeout(5)
        try:
            with context.wrap_socket(peer, server_side=True):
                errors.append("unexpected success")
        except ssl.SSLCertVerificationError:
            errors.append("rejected")


with tempfile.TemporaryDirectory() as directory:
    ca, cert, key, _ = gen_certs(directory)
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(cert, key)
    server.verify_mode = ssl.CERT_REQUIRED
    client = ssl.create_default_context(cafile=ca)
    client.load_cert_chain(cert, key)
    client.minimum_version = server.minimum_version = ssl.TLSVersion.TLSv1_3


def check(abort):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(5)
        errors = []
        worker = threading.Thread(target=reject,
                                  args=(listener, server, errors, abort))
        worker.start()
        with socket.create_connection(listener.getsockname(), timeout=5) as raw:
            with client.wrap_socket(raw, server_hostname="localhost",
                                    suppress_ragged_eofs=False) as sock:
                worker.join()
                assert errors == ["rejected"]
                if abort:
                    check_reset(sock)
                else:
                    check_alert(sock)


def check_alert(sock):
    # Read before writing. The reference peer may have sent an RST
    # after its alert, in which case a write would consume the reset.
    try:
        sock.read(1)
    except ssl.SSLError as exc:
        assert exc.reason == "TLSV1_ALERT_UNKNOWN_CA"
    else:
        raise AssertionError("expected a certificate alert")


def check_reset(sock):
    try:
        sock.write(b"data")
        sock.read(1)
    except ConnectionResetError as exc:
        assert exc.errno == errno.ECONNRESET
    except ssl.SSLEOFError:
        # OpenSSL 3.0 can leave the error queue empty on reset.
        pass
    except ssl.SSLError as exc:
        # Older CPython 3.12 releases exposed the SYS entry.
        assert type(exc) is ssl.SSLError and exc.library == "SYS"
    else:
        raise AssertionError("expected a failed connection")


check(False)
check(True)
print("rejected")
