"""Names and dataset definitions of the Retail Intelligence content; the single place install and authoring share."""
from __future__ import annotations

WORKSPACE = {"key": "retail-intelligence", "name": "Retail Intelligence",
             "description": "Sales, customers, products, cohorts and refunds of an online gift wholesaler",
             "icon": "Store", "color": "#a3492f", "sortOrder": 50}
APPLICATION = {"name": "Commerce", "slug": "commerce", "icon": "Store", "color": "#a3492f",
               "description": "Revenue, products, customer segments and cohorts, countries and the refund queue",
               "type": "BUILDER", "active": True, "sortOrder": 20}
MENU_SECTION = "Merchandising"

# Connection values travel as ${...} references; each installation sets them as Capisco environment variables.
ENVIRONMENT = {
    "RETAIL_DB_HOST": "Host of the demo PostgreSQL as Capisco sees it",
    "RETAIL_DB_PORT": "Port of the demo PostgreSQL",
    "RETAIL_DB_NAME": "Database name of the demo PostgreSQL",
    "RETAIL_READER_USER": "Read-only role for retail data (SELECT on schemas retail and retail_cockpit)",
    "RETAIL_WRITER_USER": "Role that may only change status and approver of retail.refund_requests",
}
JDBC_URL = "jdbc:postgresql://${RETAIL_DB_HOST}:${RETAIL_DB_PORT}/${RETAIL_DB_NAME}"
READER_ROLE = "capisco_retail_reader"
WRITER_ROLE = "capisco_refund_writer"
READER_SOURCE = "Retail data (demo)"
WRITER_SOURCE = "Refund decisions (demo)"
DATA_SOURCES = {
    READER_SOURCE: {"user_variable": "RETAIL_READER_USER", "role": READER_ROLE},
    WRITER_SOURCE: {"user_variable": "RETAIL_WRITER_USER", "role": WRITER_ROLE},
}

WORKFLOW_NAME = "Approve refund"
PAGES = ["Explore", "Product catalogue", "Customer 360", "Product 360", "Returns queue"]
PREVIOUS_PAGE_NAMES = {"Explore": "Commerce cockpit"}
RETIRED_PAGES: list = []
START_PAGE = "Explore"
COCKPIT = "retail_cockpit"

DATASETS = [
    {"name": "Orders", "description": "One row per sale invoice with goods revenue, units, customer and country.",
     "query": f"SELECT * FROM {COCKPIT}.orders"},
    {"name": "Order categories", "description": "Goods revenue, units and lines of each order per product category.",
     "query": f"SELECT * FROM {COCKPIT}.order_categories"},
    {"name": "Order lines",
     "description": "Every invoice line of Online Retail II (or the fallback) with its line kind and category.",
     "query": """SELECT l.*, p.category FROM retail.order_lines l JOIN retail.products p USING (stock_code)"""},
    {"name": "Product weeks",
     "description": "Units sold and returned, revenue, orders and customers per product and week.",
     "query": f"SELECT * FROM {COCKPIT}.product_week"},
    {"name": "Products",
     "description": "One row per product: category, revenue and returns of the last 365 days, stock and alerts.",
     "query": f"SELECT * FROM {COCKPIT}.product_summary"},
    {"name": "Product pairs",
     "description": "Products bought together in the last 365 days with support, confidence and lift.",
     "query": f"SELECT * FROM {COCKPIT}.product_pairs"},
    {"name": "Customers",
     "description": "One row per customer: RFM scores and segment, revenue, orders, returns, refunds and open alerts.",
     "query": f"SELECT * FROM {COCKPIT}.customer_summary"},
    {"name": "Customer segments", "description": "Averages per RFM segment, the reference of Customer 360.",
     "query": f"SELECT * FROM {COCKPIT}.segment_reference"},
    {"name": "Customer events",
     "description": "Orders, refund requests, campaigns and alerts of each customer on one time line.",
     "query": f"SELECT * FROM {COCKPIT}.customer_timeline"},
    {"name": "Cohorts", "description": "Active customers and revenue per first-order month and month of activity.",
     "query": f"SELECT * FROM {COCKPIT}.cohort_activity"},
    {"name": "Countries", "description": "Revenue, growth, orders, customers and return rate per country.",
     "query": f"SELECT * FROM {COCKPIT}.country_summary"},
    {"name": "Returns", "description": "Goods lines of cancellation invoices: what came back, in units and value.",
     "query": f"SELECT * FROM {COCKPIT}.return_lines"},
    {"name": "Refund requests",
     "description": "Refund requests with reason, status, decision and the customer's segment and flags.",
     "query": f"SELECT * FROM {COCKPIT}.refund_queue"},
    {"name": "Stock levels", "description": "Simulated weekly stock per hub and best-selling product.",
     "query": """SELECT s.*, w.name AS warehouse_name FROM retail.stock_levels s JOIN retail.warehouses w
USING (warehouse_id)"""},
    {"name": "Replenishment orders", "description": "Simulated purchase orders per hub, product and supplier.",
     "query": """SELECT r.*, s.name AS supplier_name FROM retail.replenishment_orders r JOIN retail.suppliers s
USING (supplier_id)"""},
    {"name": "Campaign results",
     "description": "Invented campaigns with the real revenue of their window against the 28 days before.",
     "query": f"SELECT * FROM {COCKPIT}.campaign_results"},
    {"name": "Retail alerts", "description": "Rule hits on products and customers, folded per week, with evidence.",
     "query": "SELECT a.*, a.evidence::text AS evidence_json FROM retail.alerts a"},
]
