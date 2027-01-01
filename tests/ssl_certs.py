"""Short-lived, local certificates for differential TLS tests."""
import os
import subprocess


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
        "-set_serial", "12345", "-out", srv_crt, "-days", "2",
        "-extfile", ext_cfg,
    ])
    run_openssl([
        "pkey", "-in", srv_key, "-aes256", "-passout", "pass:secretpw",
        "-out", srv_enc_key,
    ])
    return ca_crt, srv_crt, srv_key, srv_enc_key
