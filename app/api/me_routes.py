from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.schemas import (
    ApplicationIn,
    ApplicationOut,
    LocalImportIn,
    NotificationOut,
    ProfileStateIn,
    ProfileStateOut,
)
from app.db.models import Notification, NotificationOutbox, User, UserApplication, UserProfile
from app.db.session import get_db
from app.ingest.queue import utcnow
from app.security.sessions import require_user

router = APIRouter(prefix="/me", tags=["me"])


def _profile(db: Session, user: User) -> UserProfile:
    row = db.query(UserProfile).filter(UserProfile.user_id == user.id, UserProfile.name == "default").one_or_none()
    if row is None:
        row = UserProfile(user_id=user.id, name="default", payload={})
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


@router.get("/profile", response_model=ProfileStateOut)
def get_profile(db: Session = Depends(get_db), user: User = Depends(require_user)) -> UserProfile:
    return _profile(db, user)


@router.put("/profile", response_model=ProfileStateOut)
def put_profile(
    body: ProfileStateIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> UserProfile:
    row = _profile(db, user)
    row.payload = body.payload
    if body.monitoring_enabled is not None:
        row.monitoring_enabled = body.monitoring_enabled
    if body.alert_needs_verification is not None:
        row.alert_needs_verification = body.alert_needs_verification
    db.commit()
    db.refresh(row)
    return row


@router.get("/applications", response_model=list[ApplicationOut])
def list_applications(db: Session = Depends(get_db), user: User = Depends(require_user)) -> list[UserApplication]:
    return db.query(UserApplication).filter(UserApplication.user_id == user.id).all()


@router.put("/applications", response_model=ApplicationOut)
def upsert_application(
    body: ApplicationIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> UserApplication:
    allowed = {"saved", "applied", "interview", "offer", "rejected"}
    if body.status not in allowed:
        raise HTTPException(status_code=400, detail="Unknown application status")
    row = (
        db.query(UserApplication)
        .filter(UserApplication.user_id == user.id, UserApplication.job_id == body.job_id)
        .one_or_none()
    )
    if row is None:
        row = UserApplication(user_id=user.id, job_id=body.job_id, status=body.status, note=body.note)
        db.add(row)
    else:
        row.status = body.status
        row.note = body.note
    db.commit()
    db.refresh(row)
    return row


@router.delete("/applications/{job_id}")
def delete_application(job_id: int, db: Session = Depends(get_db), user: User = Depends(require_user)) -> dict:
    row = (
        db.query(UserApplication)
        .filter(UserApplication.user_id == user.id, UserApplication.job_id == job_id)
        .one_or_none()
    )
    if row:
        db.delete(row)
        db.commit()
    return {"ok": True}


@router.post("/import-local", response_model=ProfileStateOut)
def import_local(
    body: LocalImportIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> UserProfile:
    row = _profile(db, user)
    if row.imported_local and not body.force:
        return row
    if body.profile:
        row.payload = body.profile
    if body.shortlist:
        for job_id, value in body.shortlist.items():
            status = value if isinstance(value, str) else (value or {}).get("status") or "saved"
            note = "" if isinstance(value, str) else (value or {}).get("note") or ""
            existing = (
                db.query(UserApplication)
                .filter(UserApplication.user_id == user.id, UserApplication.job_id == int(job_id))
                .one_or_none()
            )
            if existing is None:
                db.add(UserApplication(user_id=user.id, job_id=int(job_id), status=status, note=note))
    row.imported_local = True
    db.commit()
    db.refresh(row)
    return row


@router.get("/notifications", response_model=list[NotificationOut])
def list_notifications(
    unread: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> list[NotificationOut]:
    query = db.query(Notification).filter(Notification.user_id == user.id)
    if unread:
        query = query.filter(Notification.read_at.is_(None))
    rows = query.order_by(Notification.created_at.desc()).limit(100).all()
    outbox = {
        item.notification_id: item.status
        for item in db.query(NotificationOutbox)
        .filter(NotificationOutbox.notification_id.in_([row.id for row in rows] or [0]))
        .all()
    }
    return [
        NotificationOut(
            id=row.id,
            event_type=row.event_type,
            reason=row.reason,
            job_id=row.job_id,
            evidence=row.evidence or {},
            created_at=row.created_at,
            read_at=row.read_at,
            outbox_status=outbox.get(row.id),
        )
        for row in rows
    ]


@router.post("/notifications/{notification_id}/read")
def mark_read(
    notification_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> dict:
    row = (
        db.query(Notification)
        .filter(Notification.id == notification_id, Notification.user_id == user.id)
        .one_or_none()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    row.read_at = utcnow()
    db.commit()
    return {"ok": True}


@router.post("/notifications/read-all")
def mark_all_read(db: Session = Depends(get_db), user: User = Depends(require_user)) -> dict:
    db.query(Notification).filter(Notification.user_id == user.id, Notification.read_at.is_(None)).update(
        {"read_at": utcnow()}
    )
    db.commit()
    return {"ok": True}
