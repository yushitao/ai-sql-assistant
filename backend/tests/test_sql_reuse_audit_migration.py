import sqlite3

from scripts.migrate_sql_reuse_audit import (
    NEW_COLUMNS,
    migrate_database,
)


def test_sql_reuse_audit_migration(tmp_path):
    database_path = (
        tmp_path / "test_reuse_migration.db"
    )

    connection = sqlite3.connect(
        database_path
    )

    connection.execute(
        """
        CREATE TABLE sql_audits (
            id INTEGER PRIMARY KEY,
            user_id INTEGER,
            question TEXT,
            sql_text TEXT
        )
        """
    )

    connection.execute(
        """
        INSERT INTO sql_audits (
            id,
            user_id,
            question,
            sql_text
        )
        VALUES (?, ?, ?, ?)
        """,
        (
            1,
            2,
            "统计每个产品的测试数量",
            "SELECT COUNT(*) FROM test_results",
        ),
    )

    connection.commit()
    connection.close()

    # 第一次迁移
    added_columns = migrate_database(
        database_path
    )

    assert len(added_columns) == 5

    assert set(added_columns) == set(
        NEW_COLUMNS
    )

    # 第二次迁移，验证幂等性
    second_added = migrate_database(
        database_path
    )

    assert second_added == []

    connection = sqlite3.connect(
        database_path
    )

    try:
        columns = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(sql_audits)"
            )
        }

        assert set(
            NEW_COLUMNS
        ).issubset(columns)

        row = connection.execute(
            """
            SELECT
                id,
                question,
                sql_reuse_attempted,
                sql_reused,
                sql_reuse_source_audit_id,
                sql_reuse_similarity_score,
                sql_reuse_fallback_reason
            FROM sql_audits
            WHERE id = 1
            """
        ).fetchone()

        assert row[0] == 1

        assert row[1] == (
            "统计每个产品的测试数量"
        )

        # 历史数据保持NULL
        assert row[2:] == (
            None,
            None,
            None,
            None,
            None,
        )

    finally:
        connection.close()


