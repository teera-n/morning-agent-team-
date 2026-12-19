# state.py
from typing import TypedDict, List, Optional, Literal
from pydantic import BaseModel, Field

class Directive(BaseModel):
    goal: str = Field(description="Primary objective of the task in English")
    focus_areas: List[str] = Field(description="Key areas to focus on in English")
    quality_criteria: str = Field(description="Strict quality standards required for completion")

class DispatchPlan(BaseModel):
    assigned_worker: Literal["market_intel", "core_ops"] = Field(
        description="Select the most appropriate specialist agent"
    )
    reasoning: str = Field(description="Concise technical reason in English for selecting this agent")
    task_instruction: str = Field(description="Clear, actionable instruction for the assigned agent in English")

class AgentState(TypedDict):
    current_date: str
    user_input: str
    portfolio_stocks: List[str]
    watchlist_stocks: List[str]

    directive: Optional[dict]
    dispatch_plan: Optional[dict]
    worker_output: Optional[str]
    final_report: Optional[str]
