# PostgreSQL — Overview

PostgreSQL is a full-featured client/server relational database. It runs as a separate
server process that clients connect to over a network protocol, and it is built for
concurrent multi-user workloads.

## Strengths
- Excellent concurrency: many simultaneous readers and writers via MVCC.
- Rich type system (JSONB, arrays, ranges), extensions (PostGIS), and full-text search.
- Strong access control, roles, and authentication for multi-client environments.
- Mature tooling for replication, backups, and horizontal scaling.

## Limitations
- Requires a running server: installation, configuration, and ongoing operation.
- Heavier footprint than an embedded database; overkill for single-user local tools.
- More moving parts to secure and monitor.

## Good fit
Multi-user web applications, services with concurrent writes, data that needs advanced
querying or extensions, and systems expected to scale beyond a single machine.
