
import os

import pandas as pd
import psycopg
import streamlit as st
from databricks.sdk import WorkspaceClient


st.set_page_config(
    page_title="Retail Order Intelligence",
    page_icon="🛒",
    layout="wide"
)


# ---------------------------------
# Database connection
# ---------------------------------

def get_connection():
    workspace_client = WorkspaceClient()

    credential = (
        workspace_client.postgres.generate_database_credential(
            endpoint=os.environ["ENDPOINT_NAME"]
        )
    )

    return psycopg.connect(
        host=os.environ["PGHOST"],
        port=os.environ.get("PGPORT", "5432"),
        dbname=os.environ["PGDATABASE"],
        user=os.environ["PGUSER"],
        password=credential.token,
        sslmode=os.environ.get("PGSSLMODE", "require")
    )


def read_sql(query):
    with get_connection() as conn:
        return pd.read_sql_query(query, conn)


# ---------------------------------
# Dashboard header
# ---------------------------------

st.title("🛒 Retail Order Intelligence")
st.caption("Real-Time Retail Analytics powered by Databricks Lakebase")

if st.button("🔄 Refresh Dashboard"):
    st.cache_data.clear()


# ---------------------------------
# KPI calculations
# ---------------------------------

try:
    kpi_query = """
        SELECT
            (SELECT COUNT(*) FROM retail.customers)
                AS total_customers,

            (SELECT COUNT(*) FROM retail.products)
                AS total_products,

            (SELECT COUNT(*) FROM retail.orders)
                AS total_orders,

            (SELECT COALESCE(SUM(total_amount), 0)
             FROM retail.orders)
                AS total_revenue
    """

    kpi = read_sql(kpi_query).iloc[0]

    col1, col2, col3, col4 = st.columns(4)

    col1.metric("Total Customers", int(kpi["total_customers"]))
    col2.metric("Total Products", int(kpi["total_products"]))
    col3.metric("Total Orders", int(kpi["total_orders"]))
    col4.metric(
        "Total Revenue",
        f"₹{float(kpi['total_revenue']):,.2f}"
    )

    st.divider()

    # ---------------------------------
    # Orders
    # ---------------------------------

    st.subheader("📦 Recent Orders")

    orders = read_sql("""
        SELECT
            o.order_id,
            c.first_name || ' ' || c.last_name AS customer_name,
            o.order_date,
            o.order_status,
            o.total_amount
        FROM retail.orders o
        JOIN retail.customers c
            ON o.customer_id = c.customer_id
        ORDER BY o.order_date DESC
        LIMIT 20
    """)

    st.dataframe(orders, use_container_width=True)

    # ---------------------------------
    # Product inventory
    # ---------------------------------

    st.subheader("📦 Product Inventory")

    products = read_sql("""
        SELECT
            product_id,
            product_name,
            category,
            price,
            stock_quantity,
            is_active
        FROM retail.products
        ORDER BY stock_quantity ASC
    """)

    st.dataframe(products, use_container_width=True)

    # ---------------------------------
    # Customer information
    # ---------------------------------

    st.subheader("👥 Customers")

    customers = read_sql("""
        SELECT
            customer_id,
            first_name,
            last_name,
            email,
            city
        FROM retail.customers
        ORDER BY customer_id
    """)

    st.dataframe(customers, use_container_width=True)

    st.success("Dashboard data loaded successfully.")

except Exception as e:
    st.error("Unable to load retail dashboard.")
    st.exception(e)
