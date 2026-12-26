"""Sign in to Everfit once. Run it in your own terminal:  python scripts/everfit_login.py

Your password is saved in the system keychain, so the server can renew the sign-in by itself.
The token is saved in .secrets/everfit-session.json. Neither is printed.
"""

import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from garmin_mcp.everfit import KEYRING_SERVICE, Everfit, EverfitError  # noqa: E402


def main() -> int:
    everfit = Everfit()
    email = input("Everfit email: ").strip()
    password = getpass.getpass("Everfit password (hidden): ")
    if not email or not password:
        print("Email and password are both needed.")
        return 1
    try:
        everfit.login(email, password,
                      get_otp=lambda: input("6-digit code Everfit emailed you: "))
    except EverfitError as exc:
        print(exc)
        return 1
    everfit.keychain.set_password(KEYRING_SERVICE, email, password)
    print("Signed in. Password saved in your keychain.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
