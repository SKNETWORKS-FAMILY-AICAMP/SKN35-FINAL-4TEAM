"""Issue or revoke an agent's Runner credential using trusted platform DB access."""

import argparse
import base64
import hashlib
import secrets

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from slotagent.common import db


def token_hash(token):
    return "sha256:" + hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue(conn, agent_id, public_key):
    Ed25519PublicKey.from_public_bytes(public_key)
    token = secrets.token_urlsafe(32)
    row = conn.execute(
        """UPDATE sa_agents a SET runner_token_hash=%s,runner_public_key=%s,runner_token_revoked_at=NULL
           WHERE a.agent_id=%s AND EXISTS (SELECT 1 FROM sa_agent_versions v
             WHERE v.agent_id=a.agent_id AND v.connection_type='runner') RETURNING a.agent_id""",
        (token_hash(token), public_key, agent_id),
    ).fetchone()
    if row is None:
        raise ValueError("No Runner agent matched the agent ID")
    return token


def revoke(conn, agent_id):
    return conn.execute(
        """UPDATE sa_agents SET runner_token_revoked_at=now()
           WHERE agent_id=%s AND runner_token_hash IS NOT NULL AND runner_token_revoked_at IS NULL""",
        (agent_id,),
    ).rowcount == 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    issue_parser = sub.add_parser("issue")
    issue_parser.add_argument("agent_id", type=int)
    issue_parser.add_argument("public_key_base64")
    sub.add_parser("revoke").add_argument("agent_id", type=int)
    args = parser.parse_args()
    token = None
    try:
        with db.connect() as conn:
            if args.action == "issue":
                token = issue(conn, args.agent_id, base64.b64decode(args.public_key_base64, validate=True))
            elif not revoke(conn, args.agent_id):
                raise ValueError("No active Runner token matched the agent ID")
    except ValueError as exc:
        parser.error(str(exc))
    if token is not None:
        print(token)


if __name__ == "__main__":
    main()
