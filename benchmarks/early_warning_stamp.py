"""RFC 3161 timestamps for the early warning study. The authority receives a SHA-256 and a random nonce, nothing else."""
import hashlib
import re
import ssl
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

AUTHORITY = "http://timestamp.digicert.com"
ROOT_SHA256 = "552f7bdcf1a7af9e6ce672017f4f12abf77240c78e761ac203d1d9d20ac89988"  # DigiCert Trusted Root G4


def fingerprint(pem):
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest()


def openssl(program, folder, *words):
    result = subprocess.run([program, *words], cwd=folder, capture_output=True, text=True)
    if result.returncode:
        raise ValueError(f"openssl {words[0]} failed: " + (result.stderr or result.stdout).strip()[-400:])
    return result.stdout + result.stderr


def ask(url, query):
    request = Request(url, data=query, headers={"Content-Type": "application/timestamp-query"})
    with urlopen(request, timeout=60) as stream:
        return stream.read()


def check(folder, path, program):
    """Time of the token after checking it against the file, the request with its nonce and the pinned root."""
    if fingerprint((folder / "root.pem").read_text()) != ROOT_SHA256:
        raise ValueError("Stored root is not the pinned one")
    trust = ("-CAfile", "root.pem", "-untrusted", "chain.pem")
    openssl(program, folder, "ts", "-verify", "-queryfile", "request.tsq", "-in", "response.tsr", *trust)
    openssl(program, folder, "ts", "-verify", "-data", str(path.resolve()), "-in", "response.tsr", *trust)
    text = openssl(program, folder, "ts", "-reply", "-in", "response.tsr", "-text")
    times = re.findall(r"^Time stamp: (.+?)\s*$", text, re.M)
    if len(times) != 1 or not re.search(r"^Hash Algorithm: sha256\s*$", text, re.M):
        raise ValueError("Timestamp without a single time or without SHA-256")
    return datetime.strptime(re.sub(r"\.\d+", "", times[0]), "%b %d %H:%M:%S %Y GMT").replace(tzinfo=timezone.utc)


def stamp(path, bundle, program, post=ask):
    """Keep the proof beside the file, complete or not at all."""
    place = path.with_suffix(".stamp")
    if place.exists():
        raise ValueError("This file already has a timestamp")
    certificates = re.findall(r"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----",
                              bundle.read_text(encoding="utf-8", errors="replace"), re.S)
    root = next((pem for pem in certificates if fingerprint(pem) == ROOT_SHA256), None)
    if root is None:
        raise ValueError("The pinned root certificate is not in this bundle")
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        folder = Path(temp) / "proof"
        folder.mkdir()
        (folder / "root.pem").write_bytes(root.encode() + b"\n")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        openssl(program, folder, "ts", "-query", "-digest", digest, "-sha256", "-cert", "-out", "request.tsq")
        (folder / "response.tsr").write_bytes(post(AUTHORITY, (folder / "request.tsq").read_bytes()))
        openssl(program, folder, "ts", "-reply", "-in", "response.tsr", "-token_out", "-out", "token.der")
        openssl(program, folder, "pkcs7", "-inform", "DER", "-in", "token.der", "-print_certs", "-out", "chain.pem")
        (folder / "token.der").unlink()
        moment = check(folder, path, program)
        folder.rename(place)
    return moment


def moment(path, program):
    folder = path.with_suffix(".stamp")
    if not folder.is_dir():
        raise ValueError(f"No timestamp for {path.name}")
    return check(folder, path, program)
