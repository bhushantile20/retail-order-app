import os

import psycopg
import streamlit as st
from databricks.sdk import WorkspaceClient


st.set_page_config(
    page_title="Retail Order Intelligence",
    page_icon="🛒",
    layout="wide"
)

st.title("🛒 Retail Order Intelligence")
st.caption("Lakebase PostgreSQL Connection Test")


def get_connection():
    # Read connection details injected by Databricks
    host = os.environ["PGHOST"]
    port = os.environ.get("PGPORT", "5432")
    database = os.environ["PGDATABASE"]
    user = os.environ["PGUSER"]
    sslmode = os.environ.get("PGSSLMODE", "require")

    # Generate temporary OAuth database credential
    workspace_client = WorkspaceClient()

    endpoint = os.environ["ENDPOINT_NAME"]

    credential = (
        workspace_client
        .postgres
        .generate_database_credential(endpoint=endpoint)
    )

    # Connect to Lakebase
    return psycopg.connect(
        host=host,
        port=port,
        dbname=database,
        user=user,
        password=credential.token,
        sslmode=sslmode,
        connect_timeout=15
    )


if st.button("Test Lakebase Connection"):
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT
                        current_database(),
                        current_schema(),
                        current_user
                """)

                result = cur.fetchone()

        st.success("Lakebase connection successful!")

        st.write("Database:", result[0])
        st.write("Current schema:", result[1])
        st.write("Connected user:", result[2])

        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT table_name
                    FROM information_schema.tables
                    WHERE table_schema = 'retail'
                    AND table_type = 'BASE TABLE'
                    ORDER BY table_name
                """)

                tables = cur.fetchall()

        st.subheader("Retail Database Tables")

        if tables:
            st.table([{"Table": row[0]} for row in tables])
        else:
            st.warning("No tables found in the retail schema.")

    except Exception as e:
        st.error("Lakebase connection failed.")
        st.exception(e)
