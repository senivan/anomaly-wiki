import os
import logging
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.backends import default_backend

logger = logging.getLogger(__name__)

DEFAULT_KEY_PATH = Path(os.getenv("AUTH_PRIVATE_KEY_PATH", "/etc/secrets/auth/rsa_private.pem")).resolve()


def _get_passphrase() -> bytes | None:
    """Return the key passphrase from the environment, or None if not configured."""
    raw = os.getenv("AUTH_PRIVATE_KEY_PASSPHRASE", "").strip()
    return raw.encode() if raw else None


def generate_keys(path: Path = DEFAULT_KEY_PATH) -> Path:
    """Generate a new RSA private key and save it to path, encrypted if a passphrase is set."""
    logger.info(f"Generating new RSA keys at {path}")
    path.parent.mkdir(parents=True, exist_ok=True)

    passphrase = _get_passphrase()
    encryption: serialization.KeySerializationEncryption = (
        serialization.BestAvailableEncryption(passphrase)
        if passphrase
        else serialization.NoEncryption()
    )

    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
        backend=default_backend(),
    )

    with open(path, "wb") as f:
        f.write(
            private_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=encryption,
            )
        )

    if passphrase:
        logger.info("RSA private key saved with passphrase encryption.")
    else:
        logger.warning(
            "AUTH_PRIVATE_KEY_PASSPHRASE is not set — key saved without encryption. "
            "Set this variable in production to protect the key at rest."
        )

    return path


def load_keys(path: Path = DEFAULT_KEY_PATH) -> tuple[str, str]:
    """Load RSA keys from path. Decrypts with AUTH_PRIVATE_KEY_PASSPHRASE if set."""
    if not path.exists():
        raise FileNotFoundError(
            f"Private key not found at {path}. "
            "Please ensure keys are generated and mounted correctly."
        )

    passphrase = _get_passphrase()
    if not passphrase:
        logger.warning(
            "AUTH_PRIVATE_KEY_PASSPHRASE is not set — loading private key without decryption. "
            "Set this variable in production to protect the key at rest."
        )

    try:
        with open(path, "rb") as f:
            private_key = serialization.load_pem_private_key(
                f.read(),
                password=passphrase,
                backend=default_backend(),
            )
    except (TypeError, ValueError) as exc:
        hint = (
            " If AUTH_PRIVATE_KEY_PASSPHRASE was recently added and the existing key file "
            "is unencrypted, delete the key file and regenerate it so it is re-encrypted."
        ) if passphrase else (
            " If the key file is passphrase-protected, set AUTH_PRIVATE_KEY_PASSPHRASE."
        )
        raise RuntimeError(f"Failed to load RSA private key: {exc}.{hint}") from exc

    public_key = private_key.public_key()

    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")

    public_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")

    return private_pem, public_pem
