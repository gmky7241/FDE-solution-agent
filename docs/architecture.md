# Maple Payments architecture

The application has one runtime path: Streamlit calls the bounded Maple orchestrator, which retrieves authorized Snowflake records and approved public knowledge.

```mermaid
flowchart TD
    UI[Streamlit streamlit_app.py]
    Session[Trusted demo session]
    Orch[enterprise_orchestrator]
    Tools[Authorized retrieval tools]
    SQL[ENTERPRISE_SERVICING_DB customer views]
    Search[Cortex Search ENTERPRISE_KNOWLEDGE_SEARCH]
    Model[Cortex AI_COMPLETE]
    Guard[Python authorization, allowlist, citations]

    UI --> Session
    Session --> Orch
    Orch --> Guard
    Guard --> Tools
    Tools --> SQL
    Tools --> Search
    Orch --> Model
```

Python owns session identity, reporter authorization, tool allowlisting, article eligibility, citation checks, and deterministic rendering for factual requests. Cortex `AI_COMPLETE` proposes a structured route and a grounded answer. Cortex Search indexes approved public articles only. Search filters are not authorization.

Ticket status is the loaded dataset snapshot. The source does not provide historical status reconstruction.
