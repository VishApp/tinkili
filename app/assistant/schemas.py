"""Inputs for a single assistant turn and its limited follow-up context."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.reports.windows import Period

from . import product_guide


class ReportContext(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    kind: Literal[
        "units",
        "forecast",
        "sales",
        "stock",
        "restock",
        "inventory",
        "items_sold",
        "top",
        "slow",
        "unsold",
        "out",
        "bills",
        "profit",
        "highest_profit",
        "lowest_profit",
        "average_bill",
        "margin",
        "units_total",
        "collected",
        "credit",
        "order_placed",
        "order_packed",
        "order_collected",
        "order_delivery",
        "order_queue",
        "order_ready",
        "order_to_pack",
        "order_packing",
    ]
    view: Literal["auto", "compare", "trend", "breakdown"] | None = None
    metric: Literal["profit"] | None = None
    period: Period
    horizon: Literal[1] | None = None
    item: str | None = Field(None, max_length=90)
    scope: Literal["customer", "supplier", "pending"] | None = None
    account: str | None = Field(None, pattern="^[0-9a-f]{32}$")
    revision: int | None = Field(None, ge=0)

    @model_validator(mode="after")
    def check_scope(self):
        if self.horizon is not None and (
            self.kind not in {"restock", "inventory", "forecast"} or self.period != "day"
        ):
            raise ValueError("Invalid restock horizon.")
        if self.period.startswith("next_") and self.kind != "forecast":
            raise ValueError("Invalid follow-up period.")
        if self.kind == "credit":
            if (
                self.period != "day"
                or self.item
                or self.view
                or self.metric
                or self.revision is None
            ):
                raise ValueError("Invalid balance context.")
            if self.account and self.scope not in ("customer", "supplier"):
                raise ValueError("Missing account scope.")
        elif self.scope or self.account or self.revision is not None:
            raise ValueError("Unexpected balance context.")
        return self


class Pick(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    ticket: str = Field(min_length=16, max_length=2000)
    item: str = Field(min_length=1, max_length=64)


class Plan(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    revision: int = Field(ge=0)
    text: str | None = Field(None, max_length=2000)
    action: dict | None = None
    draft: dict | None = None
    lang: str = Field("en-IN", max_length=12)
    inputLang: str | None = Field(None, min_length=1, max_length=12)
    replyLang: str | None = Field(None, min_length=1, max_length=12)
    context: ReportContext | None = None
    history: list[ReportContext] = Field(default_factory=list, max_length=4)
    reconsider: bool = False
    answerField: Literal["name", "qty", "price", "unit"] | None = None
    guide: product_guide.Guide | None = None
    receipt: str | None = Field(None, min_length=1, max_length=128)
    pick: Pick | None = None
