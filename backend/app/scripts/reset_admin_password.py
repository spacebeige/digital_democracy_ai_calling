"""Controlled local administrator password recovery and bootstrap CLI.

Usage:
    cd backend
    python3 -m app.scripts.reset_admin_password
    python3 -m app.scripts.reset_admin_password --bootstrap   # only when no ADMIN exists
"""

from __future__ import annotations

import argparse
import getpass
import re
import sys
from typing import Optional

from app.database import SessionLocal
from app.models import User
from app.security import Role, hash_password, record_audit_event


def validate_password_strength(password: str) -> Optional[str]:
    """Validate password strength and return an error message if weak, else None."""
    if len(password) < 10:
        return "Password must be at least 10 characters long."
    if not re.search(r"[A-Z]", password):
        return "Password must include at least one uppercase letter."
    if not re.search(r"[a-z]", password):
        return "Password must include at least one lowercase letter."
    if not re.search(r"\d", password):
        return "Password must include at least one digit."
    if not re.search(r"[^A-Za-z0-9]", password):
        return "Password must include at least one special character."
    return None


def _prompt_strong_password() -> str:
    while True:
        pw1 = getpass.getpass("Enter new administrator password: ")
        err = validate_password_strength(pw1)
        if err:
            print(f"[!] {err}", file=sys.stderr)
            continue
        pw2 = getpass.getpass("Confirm new administrator password: ")
        if pw1 != pw2:
            print("[!] Passwords do not match. Please try again.", file=sys.stderr)
            continue
        return pw1


def reset_existing_admin(username: Optional[str] = None) -> int:
    with SessionLocal() as db:
        admins = db.query(User).filter(User.role == Role.ADMIN.value).order_by(User.id.asc()).all()
        if not admins:
            print(
                "[!] No existing ADMIN account found in database. "
                "Run with --bootstrap to create the initial administrator.",
                file=sys.stderr,
            )
            return 1

        target: Optional[User] = None
        if username:
            target = next((a for a in admins if a.username == username), None)
            if not target:
                print(f"[!] No ADMIN account found with username '{username}'.", file=sys.stderr)
                return 1
        elif len(admins) == 1:
            target = admins[0]
        else:
            print("Multiple ADMIN accounts found:")
            for idx, a in enumerate(admins, start=1):
                print(f"  {idx}. id={a.id} username={a.username} active={a.is_active}")
            choice = input("Select account number to reset [1]: ").strip() or "1"
            if not choice.isdigit() or not (1 <= int(choice) <= len(admins)):
                print("[!] Invalid selection.", file=sys.stderr)
                return 1
            target = admins[int(choice) - 1]

        print(f"Recovering existing administrator account: id={target.id}, username={target.username}, role={target.role}, active={target.is_active}")
        confirm = input(f"Proceed with password reset for '{target.username}'? [y/N]: ").strip().lower()
        if confirm not in {"y", "yes"}:
            print("Aborted. No changes made.")
            return 1

        new_password = _prompt_strong_password()
        target.hashed_password = hash_password(new_password)
        db.commit()
        db.refresh(target)

        record_audit_event(
            db,
            request_id=None,
            actor=target.username,
            role=target.role,
            action="ADMIN_PASSWORD_RESET_CLI",
            resource=f"/auth/users/{target.id}",
            status_code=200,
            details="Password updated via local CLI recovery; existing account ID and ADMIN role preserved.",
        )

        print(
            f"[OK] Password updated for administrator '{target.username}' "
            f"(id={target.id}, role={target.role})."
        )
        print("Note: Stateless JWTs issued before this reset expire automatically per JWT_ACCESS_TOKEN_EXPIRE_MINUTES; sign out any open browser sessions.")
        return 0


def bootstrap_initial_admin(username: Optional[str] = None) -> int:
    with SessionLocal() as db:
        existing_admin = db.query(User).filter(User.role == Role.ADMIN.value).first()
        if existing_admin:
            print(
                f"[!] Bootstrap refused: ADMIN account '{existing_admin.username}' (id={existing_admin.id}) already exists. "
                "Use the default recovery mode without --bootstrap.",
                file=sys.stderr,
            )
            return 1

        chosen_user = (username or input("Enter initial administrator username [admin]: ").strip() or "admin")
        if len(chosen_user) < 2:
            print("[!] Username must be at least 2 characters.", file=sys.stderr)
            return 1
        if db.query(User).filter(User.username == chosen_user).first():
            print(f"[!] Username '{chosen_user}' already exists.", file=sys.stderr)
            return 1

        new_password = _prompt_strong_password()
        admin = User(
            username=chosen_user,
            hashed_password=hash_password(new_password),
            role=Role.ADMIN.value,
            is_active=True,
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)

        record_audit_event(
            db,
            request_id=None,
            actor=admin.username,
            role=admin.role,
            action="ADMIN_BOOTSTRAP_CLI",
            resource=f"/auth/users/{admin.id}",
            status_code=201,
            details="Initial ADMIN account created via explicit local CLI bootstrap.",
        )
        print(f"[OK] Created initial ADMIN account '{admin.username}' (id={admin.id}).")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Controlled local administrator password recovery CLI.")
    parser.add_argument("--username", help="Specific administrator username to target.", default=None)
    parser.add_argument(
        "--bootstrap",
        action="store_true",
        help="Create the first ADMIN account only if no ADMIN account exists.",
    )
    args = parser.parse_args()

    if args.bootstrap:
        return bootstrap_initial_admin(username=args.username)
    return reset_existing_admin(username=args.username)


if __name__ == "__main__":
    raise SystemExit(main())
