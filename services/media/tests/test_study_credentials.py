import shutil
import subprocess
from datetime import UTC, datetime, timedelta

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from vibechecker_media.study_credentials import study_video_signer, verify_study_video


def private_key_pem(key):
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


@pytest.fixture
def signing_material():
    authority_key = ec.generate_private_key(ec.SECP256R1())
    leaf_key = ec.generate_private_key(ec.SECP256R1())
    authority_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Local Study Test CA")])
    leaf_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Local Study Test Signer")])
    now = datetime.now(UTC)

    def issue(name, key, ca):
        authority_public_key = authority_key.public_key()
        public_key = key.public_key()
        builder = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(authority_name)
            .public_key(public_key)
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=1))
            .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
            .add_extension(
                x509.KeyUsage(True, not ca, False, False, False, ca, ca, False, False),
                critical=True,
            )
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(public_key), critical=False)
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(authority_public_key),
                critical=False,
            )
        )
        if not ca:
            builder = builder.add_extension(
                x509.ExtendedKeyUsage([ExtendedKeyUsageOID.EMAIL_PROTECTION]), critical=True
            )
        return builder.sign(authority_key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM)

    return {
        "key_pem": private_key_pem(leaf_key),
        "cert_chain_pem": issue(leaf_name, leaf_key, False).decode(),
        "trust_anchors_pem": issue(authority_name, authority_key, True).decode(),
    }


def test_study_signer_checks_the_key_and_anchor_configuration(signing_material):
    study_video_signer(**signing_material)
    wrong_key = private_key_pem(ec.generate_private_key(ec.SECP256R1()))
    with pytest.raises(ValueError, match="does not match"):
        study_video_signer(**{**signing_material, "key_pem": wrong_key})
    with pytest.raises(ValueError, match="Invalid study video signing material"):
        study_video_signer(**{**signing_material, "trust_anchors_pem": "invalid PEM"})


def test_verifies_trust_disclosure_and_the_published_bytes(tmp_path, signing_material):
    pytest.importorskip("c2pa")
    if not shutil.which("ffmpeg"):
        pytest.skip("FFmpeg is required to create a study MP4")
    source = tmp_path / "plain.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=blue:s=32x32:d=0.2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(source),
        ],
        check=True,
        timeout=15,
    )
    signed = tmp_path / "signed.mp4"
    study_video_signer(**signing_material)(source, signed)
    anchor = signing_material["trust_anchors_pem"]
    verify_study_video(signed, trust_anchors_pem=anchor)
    with pytest.raises(ValueError, match="did not verify"):
        verify_study_video(signed)

    altered = bytearray(signed.read_bytes())
    altered[altered.index(b"mdat") + 8] ^= 1
    signed.write_bytes(altered)
    with pytest.raises(ValueError, match="did not verify"):
        verify_study_video(signed, trust_anchors_pem=anchor)
