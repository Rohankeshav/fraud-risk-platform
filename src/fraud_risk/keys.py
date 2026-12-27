"""Create a tenant API key and print its hash.

The raw key is printed once. Store the hash in the tenants table. Do not
commit either value.
"""

import argparse

from fraud_risk.auth import hash_api_key, new_api_key


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Generate a tenant API key and its SHA-256 hash.")
    parser.parse_args(argv)
    api_key = new_api_key()
    print(f"api_key={api_key}")
    print(f"api_key_hash={hash_api_key(api_key)}")
    print("Store the hash. The raw key cannot be recovered from it.")


if __name__ == "__main__":
    main()
