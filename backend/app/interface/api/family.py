"""Family mode endpoints: the owner manages family accounts; every user keeps own preferences."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.foundation import auth as auth_service, family, family_reading, family_tax, invites, retirement
from app.foundation.auth import current_user, require_admin
from app.foundation.core.db import get_db
from app.foundation.core.security import limiter
from app.foundation.data_export import export_zip
from app.foundation.models.entities import User

router = APIRouter(prefix="/api", tags=["family"])


class PreferencesOut(BaseModel):
    language: str
    language_set: bool = True
    ui_mode: str
    sections: list[str]
    knowledge_level: str
    brokers: list[str] = []
    onboarded: bool


class PreferencesIn(BaseModel):
    language: str | None = Field(default=None, max_length=5)
    ui_mode: str | None = Field(default=None, max_length=8)
    sections: list[str] | None = Field(default=None, max_length=20)
    knowledge_level: str | None = Field(default=None, max_length=10)
    brokers: list[str] | None = Field(default=None, max_length=5)
    onboarded: bool | None = None


class MeOut(BaseModel):
    username: str
    role: str
    preferences: PreferencesOut


class FamilyUserOut(BaseModel):
    id: str
    username: str
    language: str
    onboarded: bool


class FamilyUserIn(BaseModel):
    username: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=8, max_length=200)
    language: str = Field(default="de", max_length=5)


class PasswordIn(BaseModel):
    password: str = Field(min_length=8, max_length=200)


class Ok(BaseModel):
    ok: bool = True


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(current_user), db: Session = Depends(get_db)) -> MeOut:
    return MeOut(username=user.username, role=user.role, preferences=PreferencesOut(**family.get_preferences(db, user)))


@router.put("/me/preferences", response_model=PreferencesOut)
def put_preferences(
    payload: PreferencesIn, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> PreferencesOut:
    return PreferencesOut(**family.save_preferences(db, user, **payload.model_dump()))


class RetirementIn(BaseModel):
    age: int = Field(ge=18, le=94)
    retire_age: int = Field(ge=18, le=94)
    monthly_need: float = Field(ge=0, le=100_000, allow_inf_nan=False)
    monthly_saving: float = Field(default=0, ge=0, le=100_000, allow_inf_nan=False)
    #: What counts as retirement money; None means everything the book shows.
    savings: float | None = Field(default=None, ge=0, le=1e9, allow_inf_nan=False)


class RetirementInputs(BaseModel):
    age: int
    retire_age: int
    monthly_need: float
    monthly_saving: float = 0
    savings: float | None = None


class RetirementFanRow(BaseModel):
    age: int
    low: float
    mid: float
    high: float


class RetirementVariant(BaseModel):
    mix: str
    lasting: float


class RetirementAssumptions(BaseModel):
    start: float
    shares: float
    bonds: float
    cash: float
    real_return: float
    volatility: float


class RetirementResult(BaseModel):
    target_age: int
    lasting: float
    median_out_age: int | None
    bad_out_age: int | None
    safe_monthly: float
    at_retirement: float
    fan: list[RetirementFanRow]
    variants: list[RetirementVariant]
    assumptions: RetirementAssumptions
    estimate: bool = True
    not_tax_advice: bool = True


class RetirementOut(BaseModel):
    inputs: RetirementInputs | None
    book_total: float
    result: RetirementResult | None
    estimate: bool = True
    not_tax_advice: bool = True


@router.get("/me/retirement", response_model=RetirementOut)
def get_retirement(user: User = Depends(current_user), db: Session = Depends(get_db)) -> RetirementOut:
    return RetirementOut(**retirement.answer(db, user.id))


@router.put("/me/retirement", response_model=RetirementOut)
def put_retirement(
    payload: RetirementIn, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> RetirementOut:
    retirement.save_inputs(db, user.id, payload.model_dump())
    return RetirementOut(**retirement.answer(db, user.id))


class TaxFundLine(BaseModel):
    name: str | None
    taxable_eur: float


class MyTaxOut(BaseModel):
    tax_year: int
    dividends_eur: float
    dividends_taxable_eur: float
    vorabpauschale_taxable_eur: float
    taxable_eur: float
    allowance_eur: float
    allowance_left_eur: float
    tax_eur: float
    funds: list[TaxFundLine]
    not_estimated: list[str]
    estimate: bool = True
    not_tax_advice: bool = True


@router.get("/me/tax-estimate", response_model=MyTaxOut)
def my_tax_estimate(
    couple: bool = False,
    church: Literal["0", "8", "9"] = "0",
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """This year's tax on the caller's own fund income. Reads no tax settings: those are the owner's."""
    return family_tax.estimate(db, user.id, couple=couple, church_pct=int(church))


class NewsLine(BaseModel):
    title: str
    url: str | None
    source: str
    ticker: str | None
    published_at: str | None


class IdeaLine(BaseModel):
    symbol: str
    name: str | None


class IdeasOut(BaseModel):
    as_of: str | None
    items: list[IdeaLine]


@router.get("/me/news", response_model=list[NewsLine])
def my_news(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return family_reading.news(db, user.id)


@router.get("/me/ideas", response_model=IdeasOut)
def my_ideas(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    """The names on the owner's latest shortlist, nothing else about it."""
    return family_reading.ideas(db)


@router.get(
    "/me/export",
    response_class=Response,
    responses={200: {"content": {"application/zip": {}}, "description": "ZIP of CSV files"}},
)
def export_my_data(user: User = Depends(current_user), db: Session = Depends(get_db)) -> Response:
    """The caller's own data as CSV files (both Settings pages, "Download my data")."""
    language = family.get_preferences(db, user)["language"]
    return Response(
        content=export_zip(db, user.id, language=language),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="quantfolio-{date.today().isoformat()}.zip"'},
    )


def _out(db: Session, u: User) -> FamilyUserOut:
    prefs = family.get_preferences(db, u)
    return FamilyUserOut(id=u.id, username=u.username, language=prefs["language"], onboarded=prefs["onboarded"])


@router.get("/family/users", response_model=list[FamilyUserOut])
def list_family(_: User = Depends(require_admin), db: Session = Depends(get_db)) -> list[FamilyUserOut]:
    return [_out(db, u) for u in family.family_users(db)]


@router.post("/family/users", response_model=FamilyUserOut)
def create_family(
    payload: FamilyUserIn, _: User = Depends(require_admin), db: Session = Depends(get_db)
) -> FamilyUserOut:
    return _out(db, family.create_family_user(db, payload.username, payload.password, payload.language))


@router.post("/family/users/{user_id}/password", response_model=Ok)
def reset_password(
    user_id: str, payload: PasswordIn, _: User = Depends(require_admin), db: Session = Depends(get_db)
) -> Ok:
    family.reset_family_password(db, user_id, payload.password)
    return Ok()


@router.delete("/family/users/{user_id}", response_model=Ok)
def delete_family(user_id: str, _: User = Depends(require_admin), db: Session = Depends(get_db)) -> Ok:
    family.delete_family_user(db, user_id)
    return Ok()


class InviteIn(BaseModel):
    language: str = Field(default="de", max_length=5)
    label: str | None = Field(default=None, max_length=80)


class InviteOut(BaseModel):
    id: str
    label: str | None
    language: str
    expires_at: datetime


class InviteCreated(InviteOut):
    token: str


class InviteCheck(BaseModel):
    valid: bool = True
    language: str


class InviteToken(BaseModel):
    token: str = Field(max_length=200)


class InviteAccept(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    username: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=8, max_length=200)


def _invite_out(i) -> dict:
    return {"id": i.id, "label": i.label, "language": i.language, "expires_at": i.expires_at}


@router.get("/family/invites", response_model=list[InviteOut])
def list_invites(_: User = Depends(require_admin), db: Session = Depends(get_db)) -> list[dict]:
    return [_invite_out(i) for i in invites.open_invites(db)]


@router.post("/family/invites", response_model=InviteCreated)
def create_invite(payload: InviteIn, owner: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    invite, token = invites.create_invite(db, owner, payload.language, payload.label)
    return {**_invite_out(invite), "token": token}


@router.delete("/family/invites/{invite_id}", response_model=Ok)
def revoke_invite(invite_id: str, _: User = Depends(require_admin), db: Session = Depends(get_db)) -> Ok:
    invites.revoke_invite(db, invite_id)
    return Ok()


# POST, not GET with the token in the path: paths end up in access logs, and the token creates an account.
@router.post("/auth/invite/check", response_model=InviteCheck)
@limiter.limit("20/minute")
def check_invite(request: Request, payload: InviteToken, db: Session = Depends(get_db)) -> InviteCheck:
    return InviteCheck(language=invites.check_invite(db, payload.token).language)


@router.post("/auth/invite/accept")
@limiter.limit("10/minute")
def accept_invite(request: Request, payload: InviteAccept, response: Response, db: Session = Depends(get_db)) -> dict:
    user = invites.accept_invite(db, payload.token, payload.username, payload.password)
    return {"session": auth_service.issue_cookie(response, user, db, request)}
