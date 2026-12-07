import base64
import hashlib
import hmac

URL_SIGNATURE_BYTES = 12


def sign(secret: str, msg: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()


def build_signature(secret: str, method: str, path: str, timestamp: str, body: bytes) -> str:
    return sign(secret, f"{method}\n{path}\n{timestamp}\n".encode() + body)


def url_signature(secret: str, payload: str) -> str:
    """96-bit base64url HMAC tag: forging still needs the secret, and URLs carrying it stay short."""
    digest = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest[:URL_SIGNATURE_BYTES]).decode()
