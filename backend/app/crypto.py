"""
Cifrado de los datos sensibles de FitLife (peso, altura y fecha de nacimiento).

Se usa Fernet, de la librería cryptography: cifra con AES-128 (modo CBC) y añade
una firma HMAC-SHA256, así que un valor manipulado en la base de datos no se puede
descifrar. La clave sale de ENCRYPTION_KEY (.env) y nunca se guarda en el código.

Los TypeDecorator permiten que los modelos sigan usando float y date con normalidad:
SQLAlchemy cifra al guardar y descifra al leer, y los routers no cambian.
"""

from datetime import date

from cryptography.fernet import Fernet
from sqlalchemy.types import Text, TypeDecorator

from app.config import settings

_fernet = Fernet(settings.ENCRYPTION_KEY.encode())


def encrypt(value: str) -> str:
    """Texto plano → texto cifrado (base64). Cada llamada da un resultado distinto."""
    return _fernet.encrypt(value.encode()).decode()


def decrypt(token: str) -> str:
    """Texto cifrado → texto plano. Falla si la clave no es la misma con la que se cifró."""
    return _fernet.decrypt(token.encode()).decode()


class EncryptedFloat(TypeDecorator):
    """Número decimal que en PostgreSQL se guarda como texto cifrado."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):  # Python → base de datos
        return None if value is None else encrypt(repr(float(value)))

    def process_result_value(self, value, dialect):  # base de datos → Python
        return None if value is None else float(decrypt(value))


class EncryptedDate(TypeDecorator):
    """Fecha que en PostgreSQL se guarda como texto cifrado (formato ISO por dentro)."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else encrypt(value.isoformat())

    def process_result_value(self, value, dialect):
        return None if value is None else date.fromisoformat(decrypt(value))
