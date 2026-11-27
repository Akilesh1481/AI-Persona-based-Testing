from typing import Optional, Literal
from pydantic import BaseModel, Field, HttpUrl

class ReviewRequest(BaseModel):
    finding_id: str
    decision: Literal["accepted", "rejected"]
    reviewer: str = "UX / QA Lead"
    comment: Optional[str] = ""

class RunRequest(BaseModel):
    target_url: Optional[str] = Field(default=None, max_length=2048)
