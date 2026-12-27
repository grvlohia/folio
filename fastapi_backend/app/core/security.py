"""Password hashing. M2 adds verification and JWTs here."""

from pwdlib import PasswordHash

# Argon2id with pwdlib's recommended parameters
password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return password_hash.hash(password)
