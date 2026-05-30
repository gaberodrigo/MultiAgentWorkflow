# SQLite — Overview

SQLite is an embedded, serverless relational database. The entire database is a single
file on disk, and the engine runs in-process with the application — there is no separate
server to install, configure, or operate.

## Strengths
- Zero configuration and zero administration; ideal for single-user and embedded apps.
- The whole database is one portable file, trivial to back up or ship.
- Extremely fast for local reads and for workloads with a single writer.
- Rock-solid reliability and the most widely deployed database engine in the world.

## Limitations
- Writes are serialized: only one writer at a time (WAL mode allows concurrent readers
  with a single writer, but not multiple concurrent writers).
- Not designed for high-concurrency, multi-client network access.
- Limited built-in user management, access control, and network protocol.
- Fewer advanced types and extensions than a full server database.

## Good fit
Single-user desktop apps, CLI tools, mobile apps, local caches, test/prototype databases,
and small websites with modest write concurrency.
