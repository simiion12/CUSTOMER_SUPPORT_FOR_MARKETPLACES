# Customer Support for Marketplaces

Customer-support platform for marketplace sellers: automatic WhatsApp messages (review requests after delivery), a conversations inbox, call lists for agents, voucher management and statistics.

The backend is event-driven: webhooks → typed events (Pydantic) → queue (ARQ on Redis) → async workers. Built with FastAPI, SQLAlchemy and PostgreSQL.

Project for the TPSS course (software design patterns).
