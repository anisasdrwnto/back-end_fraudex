from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_role
from app.models.feedback import Feedback, StatusFeedback
from app.models.histori_deteksi import HistoriDeteksi
from app.models.pesan_sms import PesanSms
from app.models.user import User, UserRole
from app.schemas.admin import (
    AdminStats,
    DeteksiAdminOut,
    DeteksiAdminPage,
    FeedbackAdminOut,
    FeedbackAdminUpdate,
    UserAdminOut,
    UserAdminUpdate,
)
from app.schemas.auth import RegisterRequest
from app.services import auth_service

router = APIRouter(prefix="/admin", tags=["admin"])


class UserAdminCreate(BaseModel):
    nama: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=64)
    role: Literal["admin", "user"] = "user"


# ----------------------------------------------------------- statistik
@router.get("/stats", response_model=AdminStats)
def statistik(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_role("admin")),
):
    baris = db.execute(
        select(HistoriDeteksi.tingkat_risiko, func.count())
        .group_by(HistoriDeteksi.tingkat_risiko)
    ).all()
    hitung = {r.value: n for r, n in baris}
    total_users = db.scalar(select(func.count()).select_from(User)) or 0
    aman = hitung.get("aman", 0)
    waspada = hitung.get("waspada", 0)
    berbahaya = hitung.get("berbahaya", 0)
    return AdminStats(
        total_users=total_users,
        total_sms=aman + waspada + berbahaya,
        aman=aman,
        waspada=waspada,
        berbahaya=berbahaya,
    )


# ------------------------------------------------------ laporan deteksi
@router.get("/deteksi", response_model=DeteksiAdminPage)
def daftar_deteksi(
    limit: int = Query(5, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    _admin: User = Depends(require_role("admin")),
):
    total = db.scalar(select(func.count()).select_from(HistoriDeteksi)) or 0
    baris = db.execute(
        select(HistoriDeteksi, PesanSms.isi_pesan, User.nama)
        .join(PesanSms, PesanSms.id_sms == HistoriDeteksi.id_sms)
        .join(User, User.id_user == HistoriDeteksi.id_user)
        .order_by(HistoriDeteksi.tanggal_deteksi.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return DeteksiAdminPage(
        total=total,
        items=[
            DeteksiAdminOut(
                id_deteksi=d.id_deteksi,
                nama_user=nama,
                isi_pesan=isi,
                tingkat_risiko=d.tingkat_risiko.value,
                skor_kepercayaan=d.skor_kepercayaan,
                tanggal_deteksi=d.tanggal_deteksi,
            )
            for d, isi, nama in baris
        ],
    )


# ------------------------------------------------------------ pengguna
def _user_out(u: User) -> UserAdminOut:
    return UserAdminOut(
        id_user=u.id_user,
        nama=u.nama,
        email=u.email,
        role=u.role.value,
        created_at=u.created_at,
    )


@router.get("/users", response_model=list[UserAdminOut])
def daftar_user(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_role("admin")),
):
    users = db.scalars(select(User).order_by(User.created_at)).all()
    return [_user_out(u) for u in users]


@router.post("/users", response_model=UserAdminOut, status_code=status.HTTP_201_CREATED)
def tambah_user(
    body: UserAdminCreate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_role("admin")),
):
    email = body.email.strip().lower()

    # Pakai alur register yang sudah ada: hash password, cek email dobel,
    # dan pembuatan ID (USR01, USR02, ...) ikut aturan yang sama.
    # CATATAN: sesuaikan nama field RegisterRequest dengan app/schemas/auth.py
    auth_service.register(
        db,
        RegisterRequest(name=body.nama.strip(), email=email, password=body.password),
    )

    u = db.scalar(select(User).where(User.email == email))
    if u is None:
        raise HTTPException(status_code=500, detail="Gagal membuat pengguna.")
    if body.role != u.role.value:
        u.role = UserRole(body.role)
        db.commit()
        db.refresh(u)
    return _user_out(u)


@router.put("/users/{id_user}", response_model=UserAdminOut)
def ubah_user(
    id_user: str,
    body: UserAdminUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_role("admin")),
):
    u = db.get(User, id_user)
    if u is None:
        raise HTTPException(status_code=404, detail="Pengguna tidak ditemukan.")
    if u.id_user == admin.id_user and body.role != "admin":
        raise HTTPException(
            status_code=400, detail="Anda tidak bisa menurunkan role akun sendiri."
        )
    u.nama = body.nama.strip()
    u.role = UserRole(body.role)
    db.commit()
    db.refresh(u)
    return _user_out(u)


@router.delete("/users/{id_user}", status_code=status.HTTP_204_NO_CONTENT)
def hapus_user(
    id_user: str,
    db: Session = Depends(get_db),
    admin: User = Depends(require_role("admin")),
):
    u = db.get(User, id_user)
    if u is None:
        raise HTTPException(status_code=404, detail="Pengguna tidak ditemukan.")
    if u.id_user == admin.id_user:
        raise HTTPException(status_code=400, detail="Anda tidak bisa menghapus akun sendiri.")
    try:
        db.delete(u)
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="Pengguna tidak bisa dihapus karena masih punya data terkait."
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------ feedback
def _fb_out(fb: Feedback, nama: str) -> FeedbackAdminOut:
    return FeedbackAdminOut(
        id_feedback=fb.id_feedback,
        nama_user=nama,
        rating=fb.rating,
        catatan_feedback=fb.catatan_feedback,
        tanggapan_admin=fb.tanggapan_admin,
        status=fb.status.value,
        tanggal_feedback=fb.tanggal_feedback,
    )


@router.get("/feedback", response_model=list[FeedbackAdminOut])
def daftar_feedback(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_role("admin")),
):
    baris = db.execute(
        select(Feedback, User.nama)
        .join(User, User.id_user == Feedback.id_user)
        .order_by(Feedback.tanggal_feedback.desc())
    ).all()
    return [_fb_out(fb, nama) for fb, nama in baris]


@router.put("/feedback/{id_feedback}", response_model=FeedbackAdminOut)
def ubah_feedback(
    id_feedback: str,
    body: FeedbackAdminUpdate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_role("admin")),
):
    fb = db.get(Feedback, id_feedback)
    if fb is None:
        raise HTTPException(status_code=404, detail="Laporan tidak ditemukan.")
    fb.status = StatusFeedback(body.status)
    tanggapan = (body.tanggapan_admin or "").strip()
    fb.tanggapan_admin = tanggapan or None
    db.commit()
    db.refresh(fb)
    nama = db.scalar(select(User.nama).where(User.id_user == fb.id_user)) or "-"
    return _fb_out(fb, nama)


@router.delete("/feedback/{id_feedback}", status_code=status.HTTP_204_NO_CONTENT)
def hapus_feedback(
    id_feedback: str,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_role("admin")),
):
    fb = db.get(Feedback, id_feedback)
    if fb is None:
        raise HTTPException(status_code=404, detail="Laporan tidak ditemukan.")
    db.delete(fb)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)