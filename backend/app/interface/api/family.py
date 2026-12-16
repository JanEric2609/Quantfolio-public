"""Family mode endpoints: the owner manages family accounts; every user keeps own preferences."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.foundation import family
from app.foundation.auth import current_user, require_admin
from app.foundation.core.db import get_db
from app.foundation.models.entities import User

router = APIRouter(prefix="/api", tags=["family"])


class PreferencesOut(BaseModel):
    language: str
    ui_mode: str
    sections: list[str]
    onboarded: bool


class PreferencesIn(BaseModel):
    language: str | None = Field(default=None, max_length=5)
    ui_mode: str | None = Field(default=None, max_length=8)
    sections: list[str] | None = Field(default=None, max_length=20)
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
