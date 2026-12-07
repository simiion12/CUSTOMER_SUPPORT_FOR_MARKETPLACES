"""Register (or re-key) a Chatwoot account and point credentials at it.

Usage (against the running compose stack; restart backend + arq-batch afterwards, clients load at startup):

    docker exec -it customer_support_for_marketplaces-arq-batch-1 python -m scripts.add_chatwoot_account \
        --account-id 7 --api-token XXX --agent-id 3 --webhook-secret YYY --credential-id <sellup-uuid> --credential-id <sellup-uuid>
"""

import argparse
import asyncio
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from src.core.database import async_session
from src.core.encryption import encrypt
from src.models import ChatwootAccount, Credential


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--account-id", type=int, required=True)
    parser.add_argument("--api-token", required=True)
    parser.add_argument("--agent-id", type=int, required=True)
    parser.add_argument("--webhook-secret", required=True)
    parser.add_argument("--credential-id", type=UUID, action="append", default=[], help="SellUp credential uuid")
    args = parser.parse_args()

    async with async_session() as session:
        stmt = pg_insert(ChatwootAccount).values(
            id=args.account_id,
            api_token=encrypt(args.api_token),
            agent_id=args.agent_id,
            webhook_secret=encrypt(args.webhook_secret),
        )
        await session.execute(
            stmt.on_conflict_do_update(
                index_elements=[ChatwootAccount.id],
                set_={col: stmt.excluded[col] for col in ("api_token", "agent_id", "webhook_secret")},
            )
        )
        if args.credential_id:
            await session.execute(
                update(Credential)
                .where(Credential.id.in_(args.credential_id))
                .values(chatwoot_account_id=args.account_id)
            )
        await session.commit()
    print(f"account {args.account_id} stored; credentials {args.credential_id} assigned; restart backend + arq-batch")


if __name__ == "__main__":
    asyncio.run(main())
