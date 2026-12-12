from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from app.core.config import settings

url = make_url(settings.DATABASE_URL).set(database="postgres")
engine = create_engine(url, pool_pre_ping=True)

try:
    with engine.connect() as connection:
        print("Python connected successfully to PostgreSQL")

        databases = connection.execute(
            text("SELECT datname, length(datname) FROM pg_database ORDER BY datname")
        ).fetchall()

        print("\nDatabases visible to Python:")
        for name, name_length in databases:
            print(repr(name), "Length:", name_length)

finally:
    engine.dispose()
