from fastapi import APIRouter, Depends, Query
from app.container import get_home_service

router = APIRouter(prefix="/home", tags=["Home"])


@router.get("")
def get_home():
    return {"message": None, "data": get_home_service().get_home_content(), "detail": None}


@router.get("/categories")
def get_categories():
    return {"message": None, "data": get_home_service().get_categories(), "detail": None}


@router.get("/suggestions")
def get_suggestions(category: str | None = Query(default=None)):
    return {"message": None, "data": get_home_service().get_suggested_questions(category), "detail": None}
