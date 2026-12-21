from sqlalchemy import (
    Boolean,
    Column,
    Float,
    Integer,
    MetaData,
    Table,
    case,
    create_engine,
    func,
    insert,
    select,
)


def test_sql_reuse_quality_aggregation() -> None:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:"
    )

    metadata = MetaData()

    audits = Table(
        "sql_audits",
        metadata,
        Column(
            "id",
            Integer,
            primary_key=True,
        ),
        Column(
            "sql_reuse_attempted",
            Boolean,
        ),
        Column(
            "sql_reused",
            Boolean,
        ),
        Column(
            "execution_success",
            Boolean,
        ),
        Column(
            "total_tokens",
            Integer,
        ),
        Column(
            "sql_reuse_similarity_score",
            Float,
        ),
    )

    metadata.create_all(engine)

    records = [
        {
            "id": 1,
            "sql_reuse_attempted": True,
            "sql_reused": True,
            "execution_success": True,
            "total_tokens": 400,
            "sql_reuse_similarity_score": 1.0,
        },
        {
            "id": 2,
            "sql_reuse_attempted": True,
            "sql_reused": False,
            "execution_success": True,
            "total_tokens": 2000,
            "sql_reuse_similarity_score": None,
        },
        {
            "id": 3,
            "sql_reuse_attempted": False,
            "sql_reused": False,
            "execution_success": True,
            "total_tokens": 1800,
            "sql_reuse_similarity_score": None,
        },
        {
            "id": 4,
            "sql_reuse_attempted": None,
            "sql_reused": None,
            "execution_success": True,
            "total_tokens": 1500,
            "sql_reuse_similarity_score": None,
        },
    ]

    with engine.begin() as connection:
        connection.execute(
            insert(audits),
            records,
        )

    statement = (
        select(
            func.count(audits.c.id).label(
                "total"
            ),
            func.coalesce(
                func.sum(
                    case(
                        (
                            audits.c.sql_reuse_attempted.is_(True),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label(
                "attempted"
            ),
            func.coalesce(
                func.sum(
                    case(
                        (
                            audits.c.sql_reused.is_(True),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label(
                "reused"
            ),
        )
        .where(
            audits.c.sql_reuse_attempted.is_not(None)
        )
    )

    with engine.connect() as connection:
        row = connection.execute(
            statement
        ).one()

    assert row.total == 3
    assert row.attempted == 2
    assert row.reused == 1

