"""Operator commands for a separate fixed-prompt study server."""
import argparse
import sys
from pathlib import Path

from .service import PHASES, create_app, issue, report, transaction
from .results import summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("prompt-study.db"))
    commands = parser.add_subparsers(dest="action", required=True)
    start = commands.add_parser("serve")
    start.add_argument("--host", default="127.0.0.1")
    start.add_argument("--port", type=int, default=8765)
    start.add_argument("--cert")
    start.add_argument("--key")
    invite = commands.add_parser("invite")
    invite.add_argument("subject")
    invite.add_argument("phase", choices=list(PHASES))
    commands.add_parser("report")
    commands.add_parser("summary")
    erase = commands.add_parser("withdraw")
    erase.add_argument("subject")
    args = parser.parse_args()
    if args.action == "invite":
        try:
            print("/#" + issue(args.db, args.subject, args.phase))
        except ValueError as error:
            parser.error(str(error))
    elif args.action == "serve":
        import uvicorn
        if bool(args.cert) != bool(args.key) or (args.host != "127.0.0.1" and not args.cert):
            parser.error("Remote service needs both --cert and --key.")
        uvicorn.run(create_app(args.db), host=args.host, port=args.port,
                    ssl_certfile=args.cert, ssl_keyfile=args.key, access_log=False)
    elif args.action == "withdraw":
        with transaction(args.db) as db:
            db.execute("DELETE FROM blocks WHERE ticket IN (SELECT id FROM tickets WHERE subject=?)",
                       (args.subject,))
            db.execute("DELETE FROM tickets WHERE subject=?", (args.subject,))
    elif args.action == "summary":
        summary(args.db, sys.stdout)
    else:
        report(args.db, sys.stdout)


if __name__ == "__main__":
    main()
