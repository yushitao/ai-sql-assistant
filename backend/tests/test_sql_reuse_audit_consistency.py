import sqlite3


def find_invalid_reuse_audits(
    connection: sqlite3.Connection,
) -> list[tuple]:
    return connection.execute(
        """
        SELECT
            id,
            sql_reuse_attempted,
            sql_reused,
            sql_reuse_source_audit_id,
            sql_reuse_similarity_score,
            sql_reuse_fallback_reason
        FROM sql_audits
        WHERE
            (
                sql_reused = 1
                AND (
                    sql_reuse_attempted IS NOT 1
                    OR sql_reuse_source_audit_id IS NULL
                    OR sql_reuse_similarity_score IS NULL
                    OR sql_reuse_similarity_score < 0
                    OR sql_reuse_similarity_score > 1
                    OR sql_reuse_fallback_reason IS NOT NULL
                )
            )
            OR
            (
                sql_reused = 0
                AND (
                    sql_reuse_source_audit_id IS NOT NULL
                    OR sql_reuse_similarity_score IS NOT NULL
                )
            )
            OR
            (
                sql_reuse_attempted = 0
                AND (
                    sql_reused IS NOT 0
                    OR sql_reuse_fallback_reason IS NOT NULL
                )
            )
            OR
            (
                sql_reuse_attempted IS NULL
                AND (
                    sql_reused IS NOT NULL
                    OR sql_reuse_source_audit_id IS NOT NULL
                    OR sql_reuse_similarity_score IS NOT NULL
                    OR sql_reuse_fallback_reason IS NOT NULL
                )
            )
        ORDER BY id
        """
    ).fetchall()


def test_sql_reuse_audit_consistency(
    tmp_path,
) -> None:
    database_path = tmp_path / "reuse_consistency.db"

    connection = sqlite3.connect(database_path)

    try:
        connection.execute(
            """
            CREATE TABLE sql_audits (
                id INTEGER PRIMARY KEY,
                sql_reuse_attempted BOOLEAN,
                sql_reused BOOLEAN,
                sql_reuse_source_audit_id INTEGER,
                sql_reuse_similarity_score FLOAT,
                sql_reuse_fallback_reason TEXT
            )
            """
        )

        records = [
            (1, None, None, None, None, None),
            (2, 1, 1, 86, 1.0, None),
            (3, 1, 0, None, None, "no_candidate"),
            (4, 0, 0, None, None, None),
        ]

        connection.executemany(
            """
            INSERT INTO sql_audits
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            records,
        )

        connection.commit()

        invalid_rows = find_invalid_reuse_audits(connection)

        assert invalid_rows == []

    finally:
        connection.close()


def test_invalid_reuse_audit_detected(
    tmp_path,
) -> None:
    database_path = tmp_path / "invalid_reuse.db"

    connection = sqlite3.connect(database_path)

    try:
        connection.execute(
            """
            CREATE TABLE sql_audits (
                id INTEGER PRIMARY KEY,
                sql_reuse_attempted BOOLEAN,
                sql_reused BOOLEAN,
                sql_reuse_source_audit_id INTEGER,
                sql_reuse_similarity_score FLOAT,
                sql_reuse_fallback_reason TEXT
            )
            """
        )

        connection.execute(
            """
            INSERT INTO sql_audits
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                1,
                1,
                1,
                None,
                1.0,
                None,
            ),
        )

        connection.commit()

        invalid_rows = find_invalid_reuse_audits(connection)

        assert len(invalid_rows) == 1
        assert invalid_rows[0][0] == 1

    finally:
        connection.close()
