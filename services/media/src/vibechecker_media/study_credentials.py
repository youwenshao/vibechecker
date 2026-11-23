"""Attach content credentials to a finished study video."""

from pathlib import Path


def sign_study_video(
    source: Path,
    destination: Path,
    *,
    key_pem: bytes,
    cert_chain_pem: str,
    timestamp_url: str | None = None,
) -> None:
    import c2pa
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = serialization.load_pem_private_key(key_pem, password=None)
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
        raise TypeError("Invalid credential signing key")

    def sign(data: bytes) -> bytes:
        return key.sign(data, ec.ECDSA(hashes.SHA256()))

    manifest = {
        "claim_generator_info": [{"name": "VibeChecker Study Videos", "version": "1"}],
        "title": "VibeChecker study video",
        "format": "video/mp4",
        "assertions": [
            {
                "label": "c2pa.actions",
                "data": {
                    "actions": [
                        {
                            "action": "c2pa.created",
                            "digitalSourceType": "http://cv.iptc.org/newscodes/digitalsourcetype/compositeWithTrainedAlgorithmicMedia",
                        }
                    ]
                },
            }
        ],
    }
    with (
        c2pa.Context() as context,
        c2pa.Signer.from_callback(
            sign, c2pa.C2paSigningAlg.ES256, cert_chain_pem, timestamp_url
        ) as signer,
        c2pa.Builder(manifest, context) as builder,
    ):
        builder.sign_file(str(source), str(destination), signer)
