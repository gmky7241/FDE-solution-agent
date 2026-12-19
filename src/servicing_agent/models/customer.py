"""Customer account contract used by retrieval tools."""

from pydantic import BaseModel


class CustomerAccount(BaseModel):
    customer_id: str
    display_name: str
    plan_id: str
    plan_name: str
    account_status: str
    region: str
    tenure_months: int
    data_origin: str
