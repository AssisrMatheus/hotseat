"""A TLS context that trusts the system's certificate authorities.

Decky runs plugins under its own frozen Python, whose OpenSSL looks for CA certificates at the
paths of the machine it was built on. On most distros those don't exist, so every HTTPS request
fails with CERTIFICATE_VERIFY_FAILED. This adds the first system CA bundle it finds. Verification
stays on; only where the trusted roots come from changes.
"""

from __future__ import annotations

import os
import ssl
from collections.abc import Sequence
from pathlib import Path

# Where distros keep the combined CA bundle: Debian/Ubuntu/Arch/SteamOS, Fedora/RHEL, openSUSE,
# Alpine and others.
SYSTEM_CA_BUNDLES: tuple[str, ...] = (
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/pki/tls/certs/ca-bundle.crt",
    "/etc/ssl/ca-bundle.pem",
    "/etc/ssl/cert.pem",
)


def find_ca_bundle(candidates: Sequence[str] = SYSTEM_CA_BUNDLES) -> Path | None:
    """The CA bundle to trust: `SSL_CERT_FILE` when it is set and exists, else the first system one."""
    override = os.environ.get("SSL_CERT_FILE")
    for raw in ([override] if override else []) + list(candidates):
        path = Path(raw)
        if path.is_file():
            return path
    return None


def system_context(candidates: Sequence[str] = SYSTEM_CA_BUNDLES) -> ssl.SSLContext:
    """A verifying client context with Python's defaults plus the system CA bundle, if any."""
    context = ssl.create_default_context()
    bundle = find_ca_bundle(candidates)
    if bundle is not None:
        context.load_verify_locations(cafile=str(bundle))
    return context
