from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

Language = Literal["auto", "en", "hi", "kn", "ta", "te", "hinglish"]
Priority = Literal["high", "medium", "low"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Login(Input):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class Registration(Login):
    name: str = Field(min_length=2, max_length=100)
    password: str = Field(min_length=12, max_length=128)


class Complaint(Input):
    subject: str = Field(min_length=3, max_length=160)
    complaint: str = Field(min_length=10, max_length=4000)
    language: Language = "auto"
    organization_id: str | None = None
    reference_id: str | None = Field(default=None, max_length=80)


class Change(Input):
    version: int = Field(ge=0)


class Reason(Change):
    reason: str = Field(min_length=3, max_length=500)


class Route(Reason):
    organization_id: str
    category: str
    priority: Priority = "medium"


class Confirm(Change):
    organization_id: str


class Transition(Change):
    status: str


class Assign(Change):
    agent_id: str


class Reroute(Reason):
    department_id: str


class Classification(Reason):
    category: str
    priority: Priority


class Message(Input):
    body: str = Field(min_length=1, max_length=4000)
    preview_id: str | None = None


class Preview(Input):
    body: str = Field(min_length=1, max_length=4000)
    language: Literal["hi", "kn", "ta", "te"]


class TextPreview(Input):
    text: str = Field(min_length=10, max_length=4000)
    language: Language = "auto"


class Org(Input):
    code: str = Field(pattern=r"^[a-z0-9-]{2,32}$")
    name: str = Field(min_length=2, max_length=120)
    sector: Literal["ecommerce", "banking", "telecom", "utilities"]
    status: Literal["PENDING", "APPROVED", "SUSPENDED"] = "PENDING"
    aliases: list[str] = Field(default_factory=list, max_length=40)
    sla_hours: dict[Priority, int] = Field(default_factory=lambda: {"high": 24, "medium": 72, "low": 120})


class Department(Input):
    code: str = Field(pattern=r"^[a-z0-9-]{2,32}$")
    name: str = Field(min_length=2, max_length=120)
    active: bool = True


class Staff(Registration):
    organization_id: str | None = None
    department_id: str | None = None


class StaffUpdate(Input):
    active: bool
    department_id: str | None = None


class Rule(Input):
    category: str
    department_id: str
    active: bool = True


class Profile(Input):
    name: str = Field(min_length=2, max_length=100)
    preferred_language: Language
