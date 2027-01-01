"""A TLS 1.3 client write after the server rejects its certificate."""
import errno
import socket
import ssl
import tempfile
import threading

from ssl_certs import gen_certs


def reject(listener, context, errors):
    with listener.accept()[0] as peer:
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

with socket.socket() as listener:
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    listener.settimeout(5)
    errors = []
    worker = threading.Thread(target=reject, args=(listener, server, errors))
    worker.start()
    with socket.create_connection(listener.getsockname(), timeout=5) as raw:
        with client.wrap_socket(raw, server_hostname="localhost",
                                suppress_ragged_eofs=False) as sock:
            # Wait for the peer to close with unread handshake records.
            worker.join()
            assert errors == ["rejected"]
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
            print("rejected")
