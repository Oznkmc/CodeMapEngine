import requests
from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/api/users")
NOTIFY = "http://notify:3000"


class User(BaseModel):
    id: int


@router.get("")
def list_users() -> list[User]:
    return []


@router.get("/{user_id}")
def get_user(user_id: int) -> User:
    return User(id=user_id)


def notify_signup(user: User):
    requests.post(f"{NOTIFY}/notify/email", json={"id": user.id})
