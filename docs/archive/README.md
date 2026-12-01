# Legacy SQL schemas

The SQL files in this directory describe the original MVP schema and are preserved for historical reference. They predate the rc.3 Alembic revision and differ from the current complaint, event, and evidence models.

- [schema.sql](schema.sql) is the original schema snapshot.
- [migrations/0001_mvp_schema.sql](migrations/0001_mvp_schema.sql) is the original bootstrap migration.

Apply the active database migrations with Alembic. See the [developer setup guide](../DEVELOPER_SETUP.md#database-migrations).
