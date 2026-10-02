import os
import json
import sqlite3
from cryptography.fernet import Fernet

VAULT_DIR = r"D:\dhoni-data\vault"
KEY_PATH = os.path.join(VAULT_DIR, "secret.key")
STORE_PATH = os.path.join(VAULT_DIR, "credentials.enc")

def _get_or_create_key():
    os.makedirs(VAULT_DIR, exist_ok=True)
    if os.path.exists(KEY_PATH):
        with open(KEY_PATH, "rb") as f:
            return f.read()
    key = Fernet.generate_key()
    with open(KEY_PATH, "wb") as f:
        f.write(key)
    return key

def store_secret(key_name, secret_value):
    key = _get_or_create_key()
    f = Fernet(key)
    data = {}
    if os.path.exists(STORE_PATH):
        with open(STORE_PATH, "rb") as f_in:
            try:
                decrypted = f.decrypt(f_in.read())
                data = json.loads(decrypted.decode())
            except Exception:
                data = {}
    data[key_name] = secret_value
    encrypted = f.encrypt(json.dumps(data).encode())
    with open(STORE_PATH, "wb") as f_out:
        f_out.write(encrypted)

def get_secret(key_name):
    key = _get_or_create_key()
    f = Fernet(key)
    if not os.path.exists(STORE_PATH):
        return None
    try:
        with open(STORE_PATH, "rb") as f_in:
            decrypted = f.decrypt(f_in.read())
            data = json.loads(decrypted.decode())
            return data.get(key_name)
    except Exception:
        return None

if __name__ == "__main__":
    import sys
    if len(sys.argv) > 2:
        store_secret(sys.argv[1], sys.argv[2])
        print(f"Stored secret for: {sys.argv[1]}")
    elif len(sys.argv) == 2:
        val = get_secret(sys.argv[1])
        print(f"Secret: {val}")
    else:
        print("Usage: python vault.py <key> <value>")
