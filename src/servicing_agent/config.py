"""Runtime constants for the servicing POC."""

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
RETAIL_ORDER_PAGE_SIZE = 5
RETAIL_DEMO_CUSTOMERS = (
    {
        "key": "A",
        "label": "Customer A",
        "customer_unique_id": "8d50f5eadf50201ccdcedfb9e2ac8455",
        "as_of_options": ("2018-08-21 00:00:00",),
    },
    {
        "key": "B",
        "label": "Customer B",
        "customer_unique_id": "7c9413ff10fed052fb495b0ad0cec637",
        "as_of_options": ("2018-04-01 12:00:00", "2018-04-18 00:00:00"),
    },
    {
        "key": "C",
        "label": "Customer C",
        "customer_unique_id": "6204c4e582a95b6a350adf6988623bfb",
        "as_of_options": ("2018-03-04 00:00:00",),
    },
    {
        "key": "D",
        "label": "Customer D",
        "customer_unique_id": "33febb33a42a35f5826a22584b127f9d",
        "as_of_options": ("2017-06-02 00:00:00",),
    },
    {
        "key": "E",
        "label": "Customer E",
        "customer_unique_id": "75a8009b779f5925f34196f17b19962a",
        "as_of_options": ("2017-12-17 00:00:00",),
    },
    {
        "key": "F",
        "label": "Customer F",
        "customer_unique_id": "13467e882eb3a701826435ee4424f2bd",
        "as_of_options": ("2018-01-01 00:00:00",),
    },
)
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
