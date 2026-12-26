"""Execute the DuckDB answer script and print each query result."""
from pathlib import Path
import duckdb

SQL_PATH = Path(__file__).with_name('answers.sql')


def main():
    con = duckdb.connect(database=':memory:')
    sql = SQL_PATH.read_text(encoding='utf-8')
    # The answer file uses one SQL statement per semicolon and no semicolons in literals.
    statements = []
    for chunk in sql.split(';'):
        lines = [line for line in chunk.splitlines() if not line.lstrip().startswith('--')]
        statement = '\n'.join(lines).strip()
        if statement:
            statements.append(statement)
    query_number = 0
    for statement in statements:
        result = con.execute(statement)
        if result.description:
            query_number += 1
            print(f"\n--- Query {query_number} ---")
            print(result.fetchdf().to_string(index=False))
    con.close()


if __name__ == '__main__':
    main()
