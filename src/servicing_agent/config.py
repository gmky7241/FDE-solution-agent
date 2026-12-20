"""Runtime constants for the telecom servicing POC."""

CONNECTION_NAME = "servicing_app"
EXPECTED_ROLE = "SERVICING_APP_ROLE"
EXPECTED_WAREHOUSE = "COMPUTE_WH"
SEARCH_SERVICE_NAME = "SERVICING_POC_DB.SEARCH.PUBLIC_POLICY_SEARCH"
RETAIL_SEARCH_SERVICE_NAME = "SERVICING_POC_DB.SEARCH.RETAIL_POLICY_SEARCH"
MODEL = "claude-sonnet-4-5"
MAX_TOOL_CALLS = 6
RETAIL_MAX_TOOL_CALLS = 8
ALLOWED_CUSTOMER_IDS = {
    "CUST_1001",
    "CUST_1002",
    "CUST_1003",
    "CUST_1004",
    "CUST_1005",
    "CUST_1006",
}
ALLOWED_TOOLS = {
    "lookup_account",
    "lookup_activity",
    "lookup_tickets",
    "lookup_ticket",
    "lookup_history",
    "search_guidance",
}
RETAIL_ALLOWED_TOOLS = {
    "get_customer_profile",
    "list_customer_orders",
    "get_order_details",
    "get_order_items",
    "get_payment_summary",
    "get_order_reviews",
    "list_tickets",
    "get_ticket",
    "get_ticket_events",
    "get_interactions",
    "search_retail_guidance",
    "get_applicable_policy",
}
