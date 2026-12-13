import argparse
from urllib.parse import urlencode

from sqlalchemy import select

from app.config import get_settings
from app.database import SessionLocal
from app.models import Room
from app.services.guest_portal import issue_guest_token


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Issue a private link for an active in-room device."
    )
    parser.add_argument("room")
    parser.add_argument("--origin", required=True, help="Frontend origin")
    args = parser.parse_args()
    with SessionLocal() as db:
        room = db.scalar(select(Room).where(Room.number == args.room))
        if room is None:
            parser.error("Room not found")
        token = issue_guest_token(room, get_settings())
    print(f"{args.origin.rstrip('/')}/guest#{urlencode({'session': token})}")


if __name__ == "__main__":
    main()
