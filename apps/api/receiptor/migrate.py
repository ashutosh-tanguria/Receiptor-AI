from sqlalchemy import inspect, text

from .config import Settings


def secure_tables(connection, tables):
    if connection.dialect.name != "postgresql":
        return
    roles = connection.execute(
        text(
            "SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated', 'service_role') "
            "AND rolname <> current_user"
        )
    ).scalars()
    grantees = ", ".join(["PUBLIC", *(f'"{role}"' for role in roles)])
    for table in tables:
        connection.exec_driver_sql(f'ALTER TABLE "{table.name}" ENABLE ROW LEVEL SECURITY')
        connection.exec_driver_sql(f'REVOKE ALL ON TABLE "{table.name}" FROM {grantees}')


def apply(engine):
    from .db import (
        AccountWorkspace,
        Base,
        Business,
        BusinessClaim,
        BusinessEvent,
        BusinessMember,
        ExpenseGroup,
        FXAttempt,
        GroupAllocation,
        GroupEvent,
        GroupInvite,
        GroupMember,
        PaymentDecision,
        PaymentImport,
        PaymentImportSource,
        TelegramBinding,
        TelegramNotification,
        TelegramPairing,
        TelegramPreference,
        TelegramUpdate,
    )

    with engine.begin() as connection:
        if engine.dialect.name == "postgresql":
            connection.execute(text("SELECT pg_advisory_xact_lock(611492763)"))
        else:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        connection.exec_driver_sql(
            "CREATE TABLE IF NOT EXISTS receiptor_schema_versions (version INTEGER PRIMARY KEY)"
        )
        versions = set(connection.execute(text("SELECT version FROM receiptor_schema_versions")).scalars())
        if 1 not in versions:
            Base.metadata.create_all(connection)
            if engine.dialect.name == "postgresql":
                for table in (*Base.metadata.sorted_tables,):
                    connection.exec_driver_sql(f'ALTER TABLE "{table.name}" ENABLE ROW LEVEL SECURITY')
                    connection.exec_driver_sql(f'REVOKE ALL ON TABLE "{table.name}" FROM PUBLIC')
                connection.exec_driver_sql("ALTER TABLE receiptor_schema_versions ENABLE ROW LEVEL SECURITY")
            connection.execute(text("INSERT INTO receiptor_schema_versions (version) VALUES (1)"))

        if 2 not in versions:
            FXAttempt.__table__.create(connection, checkfirst=True)
            if engine.dialect.name == "postgresql":
                connection.exec_driver_sql("ALTER TABLE receiptor_fx_attempts ENABLE ROW LEVEL SECURITY")
                connection.exec_driver_sql("REVOKE ALL ON TABLE receiptor_fx_attempts FROM PUBLIC")
            connection.execute(text("INSERT INTO receiptor_schema_versions (version) VALUES (2)"))

        if 3 not in versions:
            if engine.dialect.name == "postgresql":
                roles = (
                    connection.execute(
                        text(
                            "SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated', 'service_role') "
                            "AND rolname <> current_user"
                        )
                    )
                    .scalars()
                    .all()
                )
                grantees = ", ".join(["PUBLIC", *(f'"{role}"' for role in roles)])
                existing = set(inspect(connection).get_table_names())
                names = [table.name for table in Base.metadata.sorted_tables if table.name in existing]
                names.append("receiptor_schema_versions")
                for name in names:
                    connection.exec_driver_sql(f'REVOKE ALL ON TABLE "{name}" FROM {grantees}')
            connection.execute(text("INSERT INTO receiptor_schema_versions (version) VALUES (3)"))

        if 4 not in versions:
            tables = [PaymentImport.__table__, PaymentDecision.__table__]
            Base.metadata.create_all(connection, tables=tables, checkfirst=True)
            secure_tables(connection, tables)
            connection.execute(text("INSERT INTO receiptor_schema_versions (version) VALUES (4)"))

        if 5 not in versions:
            tables = [ExpenseGroup.__table__, GroupAllocation.__table__, GroupEvent.__table__]
            Base.metadata.create_all(connection, tables=tables, checkfirst=True)
            secure_tables(connection, tables)
            connection.execute(text("INSERT INTO receiptor_schema_versions (version) VALUES (5)"))

        if 6 not in versions:
            tables = [TelegramBinding.__table__, TelegramPairing.__table__, TelegramUpdate.__table__]
            Base.metadata.create_all(connection, tables=tables, checkfirst=True)
            secure_tables(connection, tables)
            connection.execute(text("INSERT INTO receiptor_schema_versions (version) VALUES (6)"))

        if 7 not in versions:
            tables = [PaymentImportSource.__table__]
            Base.metadata.create_all(connection, tables=tables, checkfirst=True)
            secure_tables(connection, tables)
            connection.execute(text("INSERT INTO receiptor_schema_versions (version) VALUES (7)"))

        if 8 not in versions:
            tables = [TelegramPreference.__table__, TelegramNotification.__table__]
            Base.metadata.create_all(connection, tables=tables, checkfirst=True)
            secure_tables(connection, tables)
            connection.execute(text("INSERT INTO receiptor_schema_versions (version) VALUES (8)"))

        if 9 not in versions:
            tables = [AccountWorkspace.__table__]
            Base.metadata.create_all(connection, tables=tables, checkfirst=True)
            secure_tables(connection, tables)
            connection.execute(text("INSERT INTO receiptor_schema_versions (version) VALUES (9)"))

        if 10 not in versions:
            tables = [GroupMember.__table__, GroupInvite.__table__]
            Base.metadata.create_all(connection, tables=tables, checkfirst=True)
            secure_tables(connection, tables)
            connection.execute(text("INSERT INTO receiptor_schema_versions (version) VALUES (10)"))

        if 11 not in versions:
            tables = [
                Business.__table__,
                BusinessMember.__table__,
                BusinessClaim.__table__,
                BusinessEvent.__table__,
            ]
            Base.metadata.create_all(connection, tables=tables, checkfirst=True)
            secure_tables(connection, tables)
            connection.execute(text("INSERT INTO receiptor_schema_versions (version) VALUES (11)"))


if __name__ == "__main__":
    from .db import Database

    Database(Settings()).migrate()
