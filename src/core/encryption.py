import base64

from cryptography.fernet import Fernet

from src.core.config import settings


def _fernet() -> Fernet:
    """Same key derivation as SellUp's CredentialEncryption so one ENCRYPTION_KEY serves both services."""
    key = settings.encryption_key.encode()[:32].ljust(32, b"\0")
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(token: str) -> str:
    return _fernet().decrypt(token.encode()).decode()
