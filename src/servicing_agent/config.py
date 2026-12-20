"""Runtime constants for the Maple Payments servicing application."""

CONNECTION_NAME = "servicing_app"
EXPECTED_WAREHOUSE = "COMPUTE_WH"
ENTERPRISE_SEARCH_SERVICE_NAME = "ENTERPRISE_SERVICING_DB.SEARCH.ENTERPRISE_KNOWLEDGE_SEARCH"
MODEL = "claude-sonnet-4-5"
ENTERPRISE_MAX_TOOL_CALLS = 8
ENTERPRISE_TICKET_PAGE_SIZE = 10
ENTERPRISE_ALLOWED_TOOLS = {
    "get_account_profile",
    "list_my_tickets",
    "get_ticket_details",
    "get_ticket_conversation",
    "get_latest_ticket_update",
    "list_available_product_guidance",
    "get_knowledge_article",
    "search_product_guidance",
}
ENTERPRISE_DEMO_SESSIONS = (
    {
        "key": "ACC-002|USER-004",
        "account_id": "ACC-002",
        "user_id": "USER-004",
        "organization": "GlobalCommerce Solutions",
    },
    {
        "key": "ACC-001|USER-003",
        "account_id": "ACC-001",
        "user_id": "USER-003",
        "organization": "TechFlow Payments Inc",
    },
    {
        "key": "ACC-001|USER-061",
        "account_id": "ACC-001",
        "user_id": "USER-061",
        "organization": "TechFlow Payments Inc",
    },
    {
        "key": "ACC-008|USER-056",
        "account_id": "ACC-008",
        "user_id": "USER-056",
        "organization": "MercadoPay",
    },
    {
        "key": "ACC-129139|USER-206959",
        "account_id": "ACC-129139",
        "user_id": "USER-206959",
        "organization": "Bishop Ceramics LLC",
    },
    {
        "key": "ACC-013|USER-059",
        "account_id": "ACC-013",
        "user_id": "USER-059",
        "organization": "Vantara",
    },
)
