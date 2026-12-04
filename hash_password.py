"""Make the salt and password hash for one users.json entry.

Run:  python hash_password.py
Type the password twice (it is not shown). Paste the two printed lines into
that user's entry in users.json. Never commit the password itself.
"""

import getpass
import json

import authz


def main():
    password = getpass.getpass("Password: ")
    if not password:
        print("Empty password, nothing done.")
        return
    if getpass.getpass("Again: ") != password:
        print("Passwords do not match, nothing done.")
        return
    salt, digest = authz.hash_password(password)
    print("Add these two lines to the user's entry in users.json:")
    print(f'"salt": {json.dumps(salt)},')
    print(f'"password_hash": {json.dumps(digest)}')


if __name__ == "__main__":
    main()
