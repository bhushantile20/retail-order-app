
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


# ---------------------------------
# Order Management
# ---------------------------------

from decimal import Decimal


def create_order(customer_id, product_id, quantity):

    with get_connection() as conn:

        with conn.transaction():

            with conn.cursor() as cur:

                # Lock product row to prevent concurrent
                # orders from overselling available stock.
                cur.execute("""
                    SELECT price, stock_quantity, is_active
                    FROM retail.products
                    WHERE product_id = %s
                    FOR UPDATE
                """, (product_id,))

                product = cur.fetchone()

                if product is None:
                    raise ValueError("Product not found.")

                price, stock, is_active = product

                if not is_active:
                    raise ValueError("Product is inactive.")

                if quantity <= 0:
                    raise ValueError("Quantity must be positive.")

                if stock < quantity:
                    raise ValueError(
                        f"Insufficient stock. Available: {stock}"
                    )

                unit_price = Decimal(str(price))
                subtotal = unit_price * quantity

                # Create order
                cur.execute("""
                    INSERT INTO retail.orders
                    (
                        customer_id,
                        order_date,
                        order_status,
                        total_amount,
                        updated_at
                    )
                    VALUES (%s, NOW(), 'PENDING', %s, NOW())
                    RETURNING order_id
                """, (customer_id, subtotal))

                order_id = cur.fetchone()[0]

                # Create order item
                cur.execute("""
                    INSERT INTO retail.order_items
                    (
                        order_id,
                        product_id,
                        quantity,
                        unit_price,
                        subtotal
                    )
                    VALUES (%s, %s, %s, %s, %s)
                """, (
                    order_id,
                    product_id,
                    quantity,
                    unit_price,
                    subtotal
                ))

                # Reduce inventory
                cur.execute("""
                    UPDATE retail.products
                    SET stock_quantity = stock_quantity - %s,
                        updated_at = NOW()
                    WHERE product_id = %s
                """, (quantity, product_id))

                return order_id


# ---------------------------------
# Create Order UI
# ---------------------------------

st.divider()

st.header("🛍️ Create New Order")

try:

    customer_data = read_sql("""
        SELECT customer_id, first_name, last_name
        FROM retail.customers
        ORDER BY first_name
    """)

    product_data = read_sql("""
        SELECT product_id, product_name, price, stock_quantity
        FROM retail.products
        WHERE is_active = TRUE
        ORDER BY product_name
    """)

    if customer_data.empty or product_data.empty:
        st.warning("Customers or active products are unavailable.")

    else:

        customers = {
            int(row.customer_id):
            f"{row.first_name} {row.last_name}"
            for row in customer_data.itertuples()
        }

        products = {
            int(row.product_id):
            {
                "name": row.product_name,
                "price": Decimal(str(row.price)),
                "stock": int(row.stock_quantity)
            }
            for row in product_data.itertuples()
        }

        with st.form("create_order_form"):

            selected_customer = st.selectbox(
                "Select Customer",
                options=list(customers.keys()),
                format_func=lambda x: customers[x]
            )

            selected_product = st.selectbox(
                "Select Product",
                options=list(products.keys()),
                format_func=lambda x: (
                    f"{products[x]['name']} | "
                    f"₹{products[x]['price']:,.2f} | "
                    f"Stock: {products[x]['stock']}"
                )
            )

            quantity = st.number_input(
                "Quantity",
                min_value=1,
                max_value=max(
                    1, products[selected_product]["stock"]
                ),
                value=1,
                step=1
            )

            total = products[selected_product]["price"] * quantity

            st.info(f"Order Total: ₹{total:,.2f}")

            submitted = st.form_submit_button(
                "Place Order",
                type="primary"
            )

            if submitted:

                try:

                    order_id = create_order(
                        selected_customer,
                        selected_product,
                        quantity
                    )

                    st.success(
                        f"Order #{order_id} created successfully!"
                    )

                    st.info(
                        "Inventory has been updated. "
                        "Refresh the dashboard to see the changes."
                    )

                except Exception as error:
                    st.error(f"Order creation failed: {error}")

except Exception as error:
    st.error(f"Unable to load order form: {error}")



# ---------------------------------
# Order Status Management
# ---------------------------------

st.divider()
st.header("📋 Update Order Status")


# ---------------------------------
# Order Status Management
# ---------------------------------

st.divider()
st.header("📋 Update Order Status")

try:
    order_data = read_sql("""
        SELECT
            o.order_id,
            c.first_name || ' ' || c.last_name AS customer_name,
            o.order_status,
            o.total_amount
        FROM retail.orders o
        JOIN retail.customers c
            ON o.customer_id = c.customer_id
        ORDER BY o.order_id DESC
    """)

    if order_data.empty:
        st.info("No orders available.")

    else:
        order_ids = order_data["order_id"].tolist()

        # Create lookup dictionary
        order_labels = {}

        for _, row in order_data.iterrows():
            order_labels[row["order_id"]] = (
                f"Order #{row['order_id']} | "
                f"{row['customer_name']} | "
                f"{row['order_status']}"
            )

        # Order selection dropdown
        selected_order = st.selectbox(
            "Select Order",
            options=order_ids,
            format_func=lambda order_id: order_labels[order_id]
        )

        current_status = order_data.loc[
            order_data["order_id"] == selected_order,
            "order_status"
        ].iloc[0]

        st.write(f"Current Status: **{current_status}**")

        allowed_statuses = [
            "PENDING",
            "CONFIRMED",
            "SHIPPED",
            "DELIVERED",
            "CANCELLED"
        ]

        new_status = st.selectbox(
            "New Order Status",
            options=allowed_statuses,
            index=(
                allowed_statuses.index(current_status)
                if current_status in allowed_statuses
                else 0
            )
        )

        if st.button("Update Order Status"):

            if new_status == current_status:
                st.warning("Order already has this status.")

            else:
                with get_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            UPDATE retail.orders
                            SET order_status = %s,
                                updated_at = NOW()
                            WHERE order_id = %s
                        """, (new_status, selected_order))

                st.success(
                    f"Order #{selected_order} updated to "
                    f"{new_status}."
                )

except Exception as e:
    st.error(f"Order status update failed: {e}")
