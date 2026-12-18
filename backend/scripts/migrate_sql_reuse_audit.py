import argparse
import sqlite3
from pathlib import Path

NEW_COLUMNS = {
    "sql_reuse_attempted": "BOOLEAN",
    "sql_reused": "BOOLEAN",
    "sql_reuse_source_audit_id": "INTEGER",
    "sql_reuse_similarity_score": "FLOAT",
    "sql_reuse_fallback_reason": "TEXT",
}


def migrate_database(
    database_path: Path,
) -> list:
    if not database_path.is_file():
        raise FileNotFoundError(
            f"数据库文件不存在：{database_path}"
        )

    connection = sqlite3.connect(
        str(database_path)
    )

    added_columns: list[str] = []

    try:
        table_exists = connection.execute(
            """
            SELECT COUNT(*) 
            FROM sqlite_master 
            WHERE type = 'table' 
            AND name = 'sql_audits' 
            """
        ).fetchone()[0]

        if not table_exists:
            raise RuntimeError(
                "数据库中不存在sql_audits表"
            )

        existing_columns = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(sql_audits)"
            ).fetchall()
        }

        for column_name, column_type in NEW_COLUMNS.items():
            if column_name in existing_columns:
                print(
                    f"[SKIP] {column_name}已存在"
                )
                continue

            sql = (
                f"ALTER TABLE sql_audits "
                f"ADD COLUMN {column_name} {column_type}"
            )

            connection.execute(sql)

            added_columns.append(
                column_name
            )

            print(
                f"[ADD] {column_name} {column_type}"
            )

        connection.commit()

        return added_columns

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="SQL复用审计字段数据库迁移"
    )

    parser.add_argument(
        "--database",
        type=Path,
        required=True,
        help="SQLite数据库文件路径",
    )

    args = parser.parse_args()

    database_path = args.database.resolve()

    print("=" * 60)
    print("SQL REUSE AUDIT MIGRATION")
    print("=" * 60)

    print(
        "DATABASE:",
        database_path,
    )

    added_columns = migrate_database(
        database_path
    )

    print("-" * 60)

    print(
        "ADDED COLUMN:",
        len(added_columns),
    )

    print(
        "MIGRATION COMPLETED"
    )


if __name__ == "__main__":
    main()


