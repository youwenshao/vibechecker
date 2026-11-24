"""Attach and verify content credentials before publishing a study video."""

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from cryptography import x509
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

_TITLE = "VibeChecker study video"
_ACTIONS = {
    "actions": [
        {
            "action": "c2pa.created",
            "description": "AI-narrated study video",
            "digitalSourceType": (
                "http://cv.iptc.org/newscodes/digitalsourcetype/compositeWithTrainedAlgorithmicMedia"
            ),
        }
    ]
}
_SETTINGS = {
    "verify": {"remote_manifest_fetch": False, "ocsp_fetch": False},
    "builder": {"thumbnail": {"enabled": False}},
}


def _check_credential(reader) -> None:
    manifest = reader.get_active_manifest() or {}
    checks = (reader.get_validation_results() or {}).get("activeManifest", {})
    successes = {row["code"] for row in checks.get("success", ())}
    assertions = manifest.get("assertions", [])
    if (
        not reader.is_embedded()
        or reader.get_validation_state() != "Trusted"
        or checks.get("failure")
        or not {"signingCredential.trusted", "claimSignature.validated", "assertion.bmffHash.match"}
        <= successes
        or manifest.get("title") != _TITLE
        or manifest.get("ingredients")
        or manifest.get("thumbnail")
        or sorted(row["label"] for row in assertions) != ["c2pa.actions.v2", "c2pa.hash.bmff.v3"]
        or next(row["data"] for row in assertions if row["label"] == "c2pa.actions.v2") != _ACTIONS
    ):
        raise ValueError("Study video content credential did not verify")


def _settings(trust_anchors_pem: str | None) -> dict:
    if trust_anchors_pem is None:
        return _SETTINGS
    return {**_SETTINGS, "trust": {"trust_anchors": trust_anchors_pem}}


def verify_study_video(path: Path, *, trust_anchors_pem: str | None = None) -> None:
    import c2pa

    with (
        c2pa.Context.from_dict(_settings(trust_anchors_pem)) as context,
        c2pa.Reader(path, context=context) as reader,
    ):
        _check_credential(reader)


def study_video_signer(
    *,
    key_pem: bytes,
    cert_chain_pem: str,
    timestamp_url: str | None = None,
    trust_anchors_pem: str | None = None,
) -> Callable[[Path, Path], None]:
    """Prepare a signer once. A successful call writes a verified MP4."""
    try:
        key = serialization.load_pem_private_key(key_pem, password=None)
        certificate = x509.load_pem_x509_certificates(cert_chain_pem.encode())[0]
        public_key = certificate.public_key()
        if trust_anchors_pem is not None:
            x509.load_pem_x509_certificates(trust_anchors_pem.encode())
    except (ValueError, TypeError, IndexError, UnsupportedAlgorithm):
        raise ValueError("Invalid study video signing material") from None
    if (
        not isinstance(key, ec.EllipticCurvePrivateKey)
        or not isinstance(key.curve, ec.SECP256R1)
        or not isinstance(public_key, ec.EllipticCurvePublicKey)
        or public_key.public_numbers() != key.public_key().public_numbers()
    ):
        raise ValueError("Study video signing key does not match the certificate")
    if not certificate.not_valid_before_utc <= datetime.now(UTC) <= certificate.not_valid_after_utc:
        raise ValueError("Study video signing certificate is outside its validity period")

    def signature(data: bytes) -> bytes:
        return key.sign(data, ec.ECDSA(hashes.SHA256()))

    def sign(source: Path, destination: Path) -> None:
        import c2pa

        manifest = {
            "claim_generator_info": [{"name": "VibeChecker Study Videos", "version": "1"}],
            "title": _TITLE,
            "format": "video/mp4",
            "assertions": [{"label": "c2pa.actions", "data": _ACTIONS}],
        }
        with (
            c2pa.Context.from_dict(_settings(trust_anchors_pem)) as context,
            c2pa.Signer.from_callback(
                signature, c2pa.C2paSigningAlg.ES256, cert_chain_pem, timestamp_url
            ) as signer,
            c2pa.Builder(manifest, context) as builder,
        ):
            builder.sign_file(str(source), str(destination), signer)
            with c2pa.Reader(destination, context=context) as reader:
                _check_credential(reader)

    return sign
