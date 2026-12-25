"""End-to-end TLS/SSL conformance test (self-contained, deterministic output)."""
import os
import socket
import ssl
import _ssl
import subprocess
import tempfile
import threading


def run_openssl(args):
    subprocess.run(
        ["openssl"] + args,
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def gen_certs(d):
    ca_key = os.path.join(d, "ca.key")
    ca_crt = os.path.join(d, "ca.crt")
    srv_key = os.path.join(d, "srv.key")
    srv_enc_key = os.path.join(d, "srv_enc.key")
    srv_csr = os.path.join(d, "srv.csr")
    srv_crt = os.path.join(d, "srv.crt")
    ext_cfg = os.path.join(d, "ext.cnf")
    with open(ext_cfg, "w") as f:
        f.write(
            "basicConstraints=CA:FALSE\n"
            "subjectAltName=DNS:localhost,IP:127.0.0.1\n"
        )
    run_openssl([
        "req", "-x509", "-newkey", "rsa:2048", "-nodes",
        "-keyout", ca_key, "-out", ca_crt, "-days", "2",
        "-subj", "/CN=TestCA/O=bpython",
    ])
    run_openssl([
        "req", "-newkey", "rsa:2048", "-nodes",
        "-keyout", srv_key, "-out", srv_csr,
        "-subj", "/CN=localhost/O=bpython",
    ])
    run_openssl([
        "x509", "-req", "-in", srv_csr, "-CA", ca_crt, "-CAkey", ca_key,
        "-CAcreateserial", "-out", srv_crt, "-days", "2", "-extfile", ext_cfg,
    ])
    run_openssl([
        "pkey", "-in", srv_key, "-aes256", "-passout", "pass:secretpw",
        "-out", srv_enc_key,
    ])
    return ca_crt, srv_crt, srv_key, srv_enc_key


def pump_bio(src_out, dst_in):
    data = src_out.read()
    if data:
        dst_in.write(data)
    return bool(data)


def bio_handshake(c_obj, c_in, c_out, s_obj, s_in, s_out):
    c_done = False
    s_done = False
    for _ in range(32):
        if not c_done:
            try:
                c_obj.do_handshake()
                c_done = True
            except ssl.SSLWantReadError:
                pass
        pump_bio(c_out, s_in)
        if not s_done:
            try:
                s_obj.do_handshake()
                s_done = True
            except ssl.SSLWantReadError:
                pass
        pump_bio(s_out, c_in)
        if c_done and s_done:
            return
    raise RuntimeError("BIO handshake did not complete")


# 1. Module metadata & primitives
print("has_flags:", _ssl.HAS_SNI, _ssl.HAS_ALPN, _ssl.HAS_TLSv1_2, _ssl.HAS_TLSv1_3)
print("ver_info_len:", len(_ssl.OPENSSL_VERSION_INFO), _ssl.OPENSSL_VERSION_NUMBER > 0)
print("rand_status:", bool(_ssl.RAND_status()))
rb = _ssl.RAND_bytes(16)
print("rand_bytes:", type(rb).__name__, len(rb))
_ssl.RAND_add(b"entropy", 1.0)
dvp = ssl.get_default_verify_paths()
print("dvp_env:", dvp.cafile is not None or dvp.openssl_cafile_env == "SSL_CERT_FILE")
t2o = _ssl.txt2obj("1.3.6.1.5.5.7.3.1")
print("txt2obj:", t2o[1], t2o[3])
print("nid2obj:", _ssl.nid2obj(t2o[0])[1])
cve = ssl.SSLCertVerificationError(1, "verify fail")
print("cve_types:", isinstance(cve, ssl.SSLError), isinstance(cve, ValueError), str(cve))

# 2. Context options & verify_mode / check_hostname rules
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
print("client_defaults:", int(ctx.verify_mode), ctx.check_hostname)
try:
    ctx.verify_mode = ssl.CERT_NONE
except ValueError as e:
    print("verify_mode_err:", "check_hostname" in str(e))
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE
ctx.check_hostname = True
print("re_enabled:", int(ctx.verify_mode), ctx.check_hostname)
ctx.hostname_checks_common_name = False
print("cn_check:", ctx.hostname_checks_common_name)
ctx.hostname_checks_common_name = True
print("cn_check2:", ctx.hostname_checks_common_name)
ctx.minimum_version = ssl.TLSVersion.TLSv1_2
ctx.maximum_version = ssl.TLSVersion.TLSv1_3
print("versions:", ctx.minimum_version == ssl.TLSVersion.TLSv1_2,
      ctx.maximum_version == ssl.TLSVersion.TLSv1_3)
print("ciphers_nonempty:", len(ctx.get_ciphers()) > 0)

# 3. MemoryBIO basics
mb = ssl.MemoryBIO()
print("mbio_empty:", mb.pending, mb.eof, mb.read())
print("mbio_write:", mb.write(b"hello"), mb.pending)
print("mbio_read:", mb.read(2), mb.read(), mb.pending)
mb.write_eof()
print("mbio_eof:", mb.eof)
try:
    mb.write(b"x")
except ssl.SSLError as e:
    print("mbio_write_after_eof:", "write_eof" in str(e))

with tempfile.TemporaryDirectory() as td:
    ca_crt, srv_crt, srv_key, srv_enc_key = gen_certs(td)

    # 4. Cert decoding & encrypted key password
    dec = _ssl._test_decode_cert(srv_crt)
    print("dec_ver:", dec["version"], "subjectAltName" in dec)
    print("dec_san:", sorted(dec["subjectAltName"]))

    sctx_pw = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    sctx_pw.load_cert_chain(srv_crt, srv_enc_key, password="secretpw")
    sctx_pw2 = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    sctx_pw2.load_cert_chain(srv_crt, srv_enc_key, password=lambda: b"secretpw")
    print("pw_loaded:", True)

    # PEM cadata & cert_store_stats & get_ca_certs
    with open(ca_crt, "r") as f:
        ca_pem = f.read()
    cctx_pem = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    cctx_pem.load_verify_locations(cadata=ca_pem)
    print("store_stats:", cctx_pem.cert_store_stats())
    print("ca_certs_cnt:", len(cctx_pem.get_ca_certs()), len(cctx_pem.get_ca_certs(binary_form=True)))

    # 5. MemoryBIO full TLS handshake + ALPN + SNI + I/O + unwrap
    sctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    sctx.load_cert_chain(srv_crt, srv_key)
    sctx.set_alpn_protocols(["http/1.1", "h2"])
    seen_sni = []
    def on_sni(sslobj, name, ctx_arg):
        seen_sni.append((name, ctx_arg is sctx))
        return None
    sctx.sni_callback = on_sni

    cctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    cctx.load_verify_locations(cafile=ca_crt)
    cctx.set_alpn_protocols(["h2", "http/1.1"])

    c_in, c_out = ssl.MemoryBIO(), ssl.MemoryBIO()
    s_in, s_out = ssl.MemoryBIO(), ssl.MemoryBIO()
    c_obj = cctx.wrap_bio(c_in, c_out, server_side=False, server_hostname="localhost")
    s_obj = sctx.wrap_bio(s_in, s_out, server_side=True)
    bio_handshake(c_obj, c_in, c_out, s_obj, s_in, s_out)

    print("sni_seen:", seen_sni)
    print("alpn:", c_obj.selected_alpn_protocol(), s_obj.selected_alpn_protocol())
    print("tls_ver:", c_obj.version() in ("TLSv1.2", "TLSv1.3"),
          c_obj.version() == s_obj.version())
    print("cipher_ok:", len(c_obj.cipher()) == 3, c_obj.compression())
    peer = c_obj.getpeercert()
    print("peer_subj:", peer["subject"])
    print("peer_der_ok:", len(c_obj.getpeercert(binary_form=True)) > 100)

    # Bidirectional encrypted data + read into bytearray
    c_obj.write(b"ping from client")
    pump_bio(c_out, s_in)
    print("srv_got:", s_obj.read(64))

    s_obj.write(b"pong from server")
    pump_bio(s_out, c_in)
    ba = bytearray(32)
    nread = c_obj.read(32, ba)
    print("cli_got:", nread, bytes(ba[:nread]))

    # Verify failure: wrong hostname -> SSLCertVerificationError
    c_in2, c_out2 = ssl.MemoryBIO(), ssl.MemoryBIO()
    s_in2, s_out2 = ssl.MemoryBIO(), ssl.MemoryBIO()
    c_bad = cctx.wrap_bio(c_in2, c_out2, server_side=False, server_hostname="wrong.example")
    s_bad = sctx.wrap_bio(s_in2, s_out2, server_side=True)
    try:
        bio_handshake(c_bad, c_in2, c_out2, s_bad, s_in2, s_out2)
        print("wrong_host: UNEXPECTED_OK")
    except ssl.SSLCertVerificationError as e:
        print("wrong_host:", isinstance(e, ValueError), e.verify_code != 0)

    # SNI callback returning fatal alert
    sctx_rej = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    sctx_rej.load_cert_chain(srv_crt, srv_key)
    sctx_rej.sni_callback = lambda obj, nm, c: ssl.ALERT_DESCRIPTION_UNRECOGNIZED_NAME
    c_in3, c_out3 = ssl.MemoryBIO(), ssl.MemoryBIO()
    s_in3, s_out3 = ssl.MemoryBIO(), ssl.MemoryBIO()
    c_rej = cctx.wrap_bio(c_in3, c_out3, server_side=False, server_hostname="localhost")
    s_rej = sctx_rej.wrap_bio(s_in3, s_out3, server_side=True)
    try:
        bio_handshake(c_rej, c_in3, c_out3, s_rej, s_in3, s_out3)
        print("sni_rej: UNEXPECTED_OK")
    except ssl.SSLError:
        print("sni_rej: raised")

    # TLS 1.2 session reuse
    sctx12 = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    sctx12.load_cert_chain(srv_crt, srv_key)
    sctx12.maximum_version = ssl.TLSVersion.TLSv1_2
    cctx12 = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    cctx12.load_verify_locations(cafile=ca_crt)
    cctx12.maximum_version = ssl.TLSVersion.TLSv1_2

    ci1, co1, si1, so1 = ssl.MemoryBIO(), ssl.MemoryBIO(), ssl.MemoryBIO(), ssl.MemoryBIO()
    co_1 = cctx12.wrap_bio(ci1, co1, server_hostname="localhost")
    so_1 = sctx12.wrap_bio(si1, so1, server_side=True)
    bio_handshake(co_1, ci1, co1, so_1, si1, so1)
    sess = co_1.session
    print("sess1:", sess is not None, co_1.session_reused, len(sess.id) > 0)

    ci2, co2, si2, so2 = ssl.MemoryBIO(), ssl.MemoryBIO(), ssl.MemoryBIO(), ssl.MemoryBIO()
    co_2 = cctx12.wrap_bio(ci2, co2, server_hostname="localhost", session=sess)
    so_2 = sctx12.wrap_bio(si2, so2, server_side=True)
    bio_handshake(co_2, ci2, co2, so_2, si2, so2)
    print("sess2_reused:", co_2.session_reused, co_2.session == sess)

    # 6. Full TLS over OS socketpair with threads + timeout
    s1, s2 = socket.socketpair()
    s1.settimeout(5.0)
    s2.settimeout(5.0)
    srv_res = []
    def srv_thread():
        with sctx.wrap_socket(s2, server_side=True) as ss:
            data = ss.recv(64)
            srv_res.append(data)
            ss.sendall(b"echo:" + data)
    th = threading.Thread(target=srv_thread)
    th.start()
    with cctx.wrap_socket(s1, server_hostname="localhost") as cs:
        cs.sendall(b"socket-tls")
        reply = cs.recv(64)
        print("sock_tls:", reply, cs.selected_alpn_protocol())
    th.join()
    print("sock_srv:", srv_res)

    # 7. Socket timeout on stalled TLS handshake
    t1, t2 = socket.socketpair()
    t1.settimeout(0.15)
    try:
        cctx.wrap_socket(t1, server_hostname="localhost")
        print("timeout_hs: UNEXPECTED_OK")
    except TimeoutError:
        print("timeout_hs: timed out")
    finally:
        t1.close()
        t2.close()
