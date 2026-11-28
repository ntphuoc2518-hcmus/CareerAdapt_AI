"""Feedback and usage statistics (5.89)."""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from backend import community
from backend.auth import AuthenticatedUser, get_current_user, require_admin_user
from backend.config import APP_VERSION

router = APIRouter(tags=["Feedback & statistics"])


class FeedbackRequest(BaseModel):
    kind: Literal["BUG", "IDEA", "CONTENT", "OTHER"] = "OTHER"
    message: str = Field(min_length=1, max_length=community.MESSAGE_MAX)
    page: Optional[str] = Field(default=None, max_length=300)


class FeedbackUpdate(BaseModel):
    status: Literal["NEW", "IN_PROGRESS", "DONE", "DECLINED"]
    admin_note: str = Field(default="", max_length=community.NOTE_MAX)


@router.post("/feedback", status_code=201)
def send_feedback(body: FeedbackRequest, current_user: AuthenticatedUser = Depends(get_current_user)):
    return {"feedback": community.submit(current_user.user_id, body.kind, body.message, body.page, APP_VERSION)}


@router.get("/me/feedback")
def my_feedback(current_user: AuthenticatedUser = Depends(get_current_user)):
    return {"items": community.mine(current_user.user_id)}


@router.get("/admin/feedback")
def feedback_inbox(state: Optional[Literal["NEW", "IN_PROGRESS", "DONE", "DECLINED"]] = Query(default=None, alias="status"),
                   admin_user: AuthenticatedUser = Depends(require_admin_user)):
    return {"items": community.inbox(state)}


@router.patch("/admin/feedback/{feedback_id}")
def answer_feedback(feedback_id: str, body: FeedbackUpdate, admin_user: AuthenticatedUser = Depends(require_admin_user)):
    return {"feedback": community.update(feedback_id, body.status, body.admin_note, admin_user.user_id)}


@router.get("/admin/stats")
def usage_statistics(days: int = Query(default=14, ge=7, le=60), admin_user: AuthenticatedUser = Depends(require_admin_user)):
    return community.statistics(days)


class ShareRequest(BaseModel):
    show_full_name: bool = False


@router.get("/me/public-profile")
def public_profile_state(current_user: AuthenticatedUser = Depends(get_current_user)):
    return community.profile_share_state(current_user.user_id)


@router.post("/me/public-profile")
def start_sharing(body: ShareRequest, current_user: AuthenticatedUser = Depends(get_current_user)):
    """Makes a new link; any older link stops working. The link is returned only here."""
    return community.share_profile(current_user.user_id, body.show_full_name)


@router.delete("/me/public-profile")
def stop_sharing(current_user: AuthenticatedUser = Depends(get_current_user)):
    return community.stop_sharing(current_user.user_id)


@router.get("/public/profile/{token}")
def read_public_profile(token: str):
    """No sign-in: what the learner chose to share."""
    return community.public_profile(token)
