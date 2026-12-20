from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

APP_PATH = Path(__file__).resolve().parents[2] / "streamlit_app.py"


def test_enterprise_app_uses_demo_controls_and_clears_on_switch():
    with (
        patch("servicing_agent.ui.runtime.open_enterprise_connection", return_value=object()),
        patch(
            "servicing_agent.agent.enterprise_orchestrator.run_enterprise_turn",
            return_value={
                "answer": "I found 2 tickets for this session. Ask about a ticket by its ID.",
                "action": "answer",
                "source_ids": ["TKT-1"],
                "ticket_rows": [
                    {"ticket_id": "TKT-1", "status": "open", "subject": "Example"},
                    {"ticket_id": "TKT-2", "status": "open", "subject": "Example"},
                ],
                "show_tickets": True,
                "has_more": False,
                "context": {"scope": ("ACC-002", "USER-004", "reporter")},
                "diagnostics": {"intent": "ticket_list", "action": "answer", "latency_ms": 12},
            },
        ),
    ):
        at = AppTest.from_file(str(APP_PATH), default_timeout=10).run()
        assert not at.exception
        assert at.expander(key="demo_controls").label == "Demo Controls"
        assert len(at.selectbox(key="session_selector").options) == 6
        at.button(key="suggest_open").click().run()
        assert not at.exception
        rendered = " ".join(str(item.value) for item in [*at.text, *at.markdown])
        assert "Show my open tickets." in rendered
        at.selectbox(key="session_selector").select("ACC-001|USER-003").run()
        rendered = " ".join(str(item.value) for item in [*at.text, *at.markdown])
        assert "Show my open tickets." not in rendered
        assert not at.session_state["messages"]
