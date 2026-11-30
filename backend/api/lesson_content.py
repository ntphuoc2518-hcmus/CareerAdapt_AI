"""Administrator routes for AI-written lesson content (6.0). Learners read approved content through the lesson page."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from backend import lesson_content
from backend.auth import AuthenticatedUser, require_admin_user

router = APIRouter(prefix="/admin", tags=["Lesson content"])


class ContentBody(BaseModel):
    content: dict[str, Any]


class DecisionBody(BaseModel):
    decision: Literal["APPROVE", "REJECT"]
    note: str = Field(default="", max_length=500)


@router.get("/lesson-content")
def lesson_content_status(admin: AuthenticatedUser = Depends(require_admin_user)):
    return lesson_content.status_by_activity()


@router.get("/activities/{activity_id}/lesson-content")
def lesson_content_overview(activity_id: str, admin: AuthenticatedUser = Depends(require_admin_user)):
    return lesson_content.admin_overview(activity_id)


@router.post("/activities/{activity_id}/lesson-content/generate", status_code=201)
def generate_lesson_content(activity_id: str, admin: AuthenticatedUser = Depends(require_admin_user)):
    return lesson_content.generate_draft(activity_id, str(admin.user_id))


@router.put("/lesson-content/{content_id}")
def save_lesson_content(content_id: str, body: ContentBody, admin: AuthenticatedUser = Depends(require_admin_user)):
    return lesson_content.save_draft(content_id, body.content)


@router.post("/lesson-content/{content_id}/recheck-links")
def recheck_lesson_links(content_id: str, admin: AuthenticatedUser = Depends(require_admin_user)):
    return lesson_content.recheck_links(content_id)


@router.post("/lesson-content/{content_id}/decision")
def decide_lesson_content(content_id: str, body: DecisionBody, admin: AuthenticatedUser = Depends(require_admin_user)):
    return lesson_content.decide(content_id, body.decision, str(admin.user_id), body.note)


@router.post("/lesson-content/{content_id}/retire")
def retire_lesson_content(content_id: str, admin: AuthenticatedUser = Depends(require_admin_user)):
    return lesson_content.retire(content_id, str(admin.user_id))
