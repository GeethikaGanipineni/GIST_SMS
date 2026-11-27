"""Public student application, correction, and status-tracking routes."""

from datetime import date
from pathlib import Path
import re
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlmodel import Session, select

from app.config import settings
from app.database import get_session
from app.models.academics import Department, Student
from app.models.registration import Quota, Registration, RegistrationStatus


router = APIRouter()
APP_DIR = Path(__file__).resolve().parent.parent
templates = Jinja2Templates(directory=str(APP_DIR / "templates"))
UPLOAD_ROOT = settings.UPLOADS_DIR / "registrations"
MAX_UPLOAD_BYTES = 2 * 1024 * 1024
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".pdf"}
UPLOAD_FIELDS = {
    "photo": "photo_path",
    "marks_memo": "marks_memo_path",
    "id_proof": "id_proof_path",
}


def _render_form(
    request: Request,
    session: Session,
    *,
    values: Optional[dict] = None,
    errors: Optional[list[str]] = None,
    registration: Optional[Registration] = None,
):
    departments = session.exec(select(Department).order_by(Department.name)).all()
    return templates.TemplateResponse(
        request=request,
        name="register/form.html",
        context={
            "page_title": "First-year student registration",
            "app_name": settings.APP_NAME,
            "departments": departments,
            "quotas": list(Quota),
            "values": values or {},
            "errors": errors or [],
            "registration": registration,
            "is_edit": registration is not None,
        },
    )


def _age_on(birth_date: date, today: Optional[date] = None) -> int:
    today = today or date.today()
    return today.year - birth_date.year - (
        (today.month, today.day) < (birth_date.month, birth_date.day)
    )


def _validate_upload(
    upload: Optional[UploadFile],
    label: str,
    required: bool,
) -> Optional[str]:
    if upload is None or not upload.filename:
        return f"{label} is required." if required else None

    extension = Path(upload.filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        return f"{label}: only .jpg, .jpeg, .png, and .pdf files are allowed."

    return None


async def _read_and_validate_uploads(
    uploads: dict[str, Optional[UploadFile]],
    *,
    require_all: bool,
) -> tuple[dict[str, tuple[str, bytes]], list[str]]:
    prepared: dict[str, tuple[str, bytes]] = {}
    errors: list[str] = []

    for field_name, upload in uploads.items():
        label = field_name.replace("_", " ").replace("photo", "Photo").title()
        error = _validate_upload(upload, label, required=require_all)
        if error:
            errors.append(error)
            continue

        if upload is None or not upload.filename:
            continue

        content = await upload.read(MAX_UPLOAD_BYTES + 1)
        if len(content) > MAX_UPLOAD_BYTES:
            errors.append(f"{label} must be no larger than 2 MB.")
            continue

        extension = Path(upload.filename).suffix.lower()
        prepared[field_name] = (extension, content)

    return prepared, errors


def _form_values(
    full_name: str,
    dob: str,
    gender: str,
    phone: str,
    email: str,
    parent_name: str,
    department_id: str,
    quota: str,
    entrance_rank: str,
    tenth_percent: str,
    inter_percent: str,
) -> dict[str, str]:
    return {
        "full_name": full_name,
        "dob": dob,
        "gender": gender,
        "phone": phone,
        "email": email,
        "parent_name": parent_name,
        "department_id": department_id,
        "quota": quota,
        "entrance_rank": entrance_rank,
        "tenth_percent": tenth_percent,
        "inter_percent": inter_percent,
    }


def _validate_form(values: dict[str, str]) -> tuple[dict, list[str]]:
    errors: list[str] = []
    required_labels = {
        "full_name": "Full name",
        "dob": "Date of birth",
        "gender": "Gender",
        "phone": "Phone",
        "email": "Email",
        "parent_name": "Parent or guardian name",
        "department_id": "Branch",
        "quota": "Admission quota",
        "tenth_percent": "10th percentage",
        "inter_percent": "12th percentage",
    }

    for field_name, label in required_labels.items():
        if not values[field_name].strip():
            errors.append(f"{label} is required.")

    parsed: dict = {}

    if values["dob"].strip():
        try:
            parsed["dob"] = date.fromisoformat(values["dob"])
            if _age_on(parsed["dob"]) < 16:
                errors.append("The student must be at least 16 years old.")
        except ValueError:
            errors.append("Enter a valid date of birth.")

    if values["phone"].strip() and not re.fullmatch(
        r"\d{10}", values["phone"].strip()
    ):
        errors.append("Phone number must contain exactly 10 digits.")

    for field_name, label in (
        ("tenth_percent", "10th percentage"),
        ("inter_percent", "12th percentage"),
    ):
        value = values[field_name].strip()
        if value:
            try:
                parsed[field_name] = float(value)
                if not 0 <= parsed[field_name] <= 100:
                    errors.append(f"{label} must be between 0 and 100.")
            except ValueError:
                errors.append(f"{label} must be a number between 0 and 100.")

    if values["department_id"].strip():
        try:
            parsed["department_id"] = int(values["department_id"])
        except ValueError:
            errors.append("Choose a valid branch.")

    try:
        parsed["quota"] = Quota(values["quota"])
    except ValueError:
        if values["quota"].strip():
            errors.append("Choose a valid admission quota.")

    if values["entrance_rank"].strip():
        try:
            parsed["entrance_rank"] = int(values["entrance_rank"])
            if parsed["entrance_rank"] < 1:
                errors.append("Entrance rank must be a positive whole number.")
        except ValueError:
            errors.append("Entrance rank must be a whole number.")
    else:
        parsed["entrance_rank"] = None

    return parsed, errors


def _next_reference(session: Session) -> str:
    registrations = session.exec(select(Registration)).all()
    highest_id = max(
        (registration.id or 0 for registration in registrations),
        default=0,
    )
    return f"REG-{settings.ADMISSION_YEAR}-{highest_id + 1:05d}"


def _save_uploads(
    reference_no: str,
    uploads: dict[str, tuple[str, bytes]],
) -> dict[str, str]:
    target_dir = UPLOAD_ROOT / reference_no
    target_dir.mkdir(parents=True, exist_ok=True)

    saved_paths: dict[str, str] = {}
    for field_name, (extension, content) in uploads.items():
        relative_path = (
            Path("uploads")
            / "registrations"
            / reference_no
            / f"{field_name}{extension}"
        )
        (settings.UPLOADS_DIR.parent / relative_path).write_bytes(content)
        saved_paths[UPLOAD_FIELDS[field_name]] = relative_path.as_posix()

    return saved_paths


def _registration_data(values: dict[str, str], parsed: dict) -> dict:
    return {
        "full_name": values["full_name"].strip(),
        "dob": parsed.get("dob"),
        "gender": values["gender"].strip(),
        "phone": values["phone"].strip(),
        "email": values["email"].strip(),
        "parent_name": values["parent_name"].strip(),
        "department_id": parsed.get("department_id"),
        "quota": parsed.get("quota"),
        "entrance_rank": parsed.get("entrance_rank"),
        "tenth_percent": parsed.get("tenth_percent"),
        "inter_percent": parsed.get("inter_percent"),
    }


@router.get("/register", name="register")
def registration_page(
    request: Request,
    session: Session = Depends(get_session),
):
    return _render_form(request, session)


@router.post("/register", name="register_submit")
async def registration_submit(
    request: Request,
    full_name: str = Form(""),
    dob: str = Form(""),
    gender: str = Form(""),
    phone: str = Form(""),
    email: str = Form(""),
    parent_name: str = Form(""),
    department_id: str = Form(""),
    quota: str = Form(""),
    entrance_rank: str = Form(""),
    tenth_percent: str = Form(""),
    inter_percent: str = Form(""),
    photo: Optional[UploadFile] = File(None),
    marks_memo: Optional[UploadFile] = File(None),
    id_proof: Optional[UploadFile] = File(None),
    session: Session = Depends(get_session),
):
    values = _form_values(
        full_name,
        dob,
        gender,
        phone,
        email,
        parent_name,
        department_id,
        quota,
        entrance_rank,
        tenth_percent,
        inter_percent,
    )
    parsed, errors = _validate_form(values)

    if (
        parsed.get("department_id") is not None
        and session.get(Department, parsed["department_id"]) is None
    ):
        errors.append("Choose a valid branch.")

    uploads, upload_errors = await _read_and_validate_uploads(
        {"photo": photo, "marks_memo": marks_memo, "id_proof": id_proof},
        require_all=True,
    )
    errors.extend(upload_errors)

    if errors:
        return _render_form(request, session, values=values, errors=errors)

    reference_no = _next_reference(session)
    saved_paths = _save_uploads(reference_no, uploads)
    registration = Registration(
        reference_no=reference_no,
        **_registration_data(values, parsed),
        **saved_paths,
        status=RegistrationStatus.pending,
    )
    session.add(registration)
    session.commit()

    return RedirectResponse(
        f"/register/done/{reference_no}",
        status_code=303,
    )


@router.get("/register/done/{reference_no}", name="registration_done")
def registration_done(reference_no: str, request: Request):
    return templates.TemplateResponse(
        request=request,
        name="register/done.html",
        context={
            "page_title": "Application submitted",
            "app_name": settings.APP_NAME,
            "reference_no": reference_no,
        },
    )


@router.get("/register/status", name="registration_status")
def registration_status(
    request: Request,
    reference_no: str = "",
    session: Session = Depends(get_session),
):
    registration = None
    student = None
    department = None
    error = None

    if reference_no:
        registration = session.exec(
            select(Registration).where(
                Registration.reference_no == reference_no.strip()
            )
        ).first()

        if registration is None:
            error = "We couldn't find an application with that reference number."
        else:
            department = session.get(Department, registration.department_id)
            if registration.student_id:
                student = session.get(Student, registration.student_id)

    return templates.TemplateResponse(
        request=request,
        name="register/status.html",
        context={
            "page_title": "Track your application",
            "app_name": settings.APP_NAME,
            "reference_no": reference_no,
            "registration": registration,
            "department": department,
            "student": student,
            "error": error,
        },
    )


@router.get("/register/edit/{reference_no}", name="registration_edit")
def registration_edit(
    reference_no: str,
    request: Request,
    session: Session = Depends(get_session),
):
    registration = session.exec(
        select(Registration).where(Registration.reference_no == reference_no)
    ).first()

    if registration is None or registration.status != RegistrationStatus.correction:
        return RedirectResponse("/register/status", status_code=303)

    values = {
        "full_name": registration.full_name,
        "dob": registration.dob.isoformat(),
        "gender": registration.gender,
        "phone": registration.phone,
        "email": registration.email,
        "parent_name": registration.parent_name,
        "department_id": str(registration.department_id),
        "quota": registration.quota.value,
        "entrance_rank": str(registration.entrance_rank or ""),
        "tenth_percent": str(registration.tenth_percent),
        "inter_percent": str(registration.inter_percent),
    }
    return _render_form(
        request,
        session,
        values=values,
        registration=registration,
    )


@router.post(
    "/register/edit/{reference_no}",
    name="registration_edit_submit",
)
async def registration_edit_submit(
    reference_no: str,
    request: Request,
    full_name: str = Form(""),
    dob: str = Form(""),
    gender: str = Form(""),
    phone: str = Form(""),
    email: str = Form(""),
    parent_name: str = Form(""),
    department_id: str = Form(""),
    quota: str = Form(""),
    entrance_rank: str = Form(""),
    tenth_percent: str = Form(""),
    inter_percent: str = Form(""),
    photo: Optional[UploadFile] = File(None),
    marks_memo: Optional[UploadFile] = File(None),
    id_proof: Optional[UploadFile] = File(None),
    session: Session = Depends(get_session),
):
    registration = session.exec(
        select(Registration).where(Registration.reference_no == reference_no)
    ).first()

    if registration is None or registration.status != RegistrationStatus.correction:
        return RedirectResponse("/register/status", status_code=303)

    values = _form_values(
        full_name,
        dob,
        gender,
        phone,
        email,
        parent_name,
        department_id,
        quota,
        entrance_rank,
        tenth_percent,
        inter_percent,
    )
    parsed, errors = _validate_form(values)

    if (
        parsed.get("department_id") is not None
        and session.get(Department, parsed["department_id"]) is None
    ):
        errors.append("Choose a valid branch.")

    uploads, upload_errors = await _read_and_validate_uploads(
        {"photo": photo, "marks_memo": marks_memo, "id_proof": id_proof},
        require_all=False,
    )
    errors.extend(upload_errors)

    if errors:
        return _render_form(
            request,
            session,
            values=values,
            errors=errors,
            registration=registration,
        )

    for field_name, value in _registration_data(values, parsed).items():
        setattr(registration, field_name, value)

    for field_name, value in _save_uploads(reference_no, uploads).items():
        setattr(registration, field_name, value)

    registration.status = RegistrationStatus.pending
    registration.hod_remarks = None
    registration.decided_at = None
    registration.decided_by_user_id = None

    session.add(registration)
    session.commit()

    return RedirectResponse(
        f"/register/done/{reference_no}",
        status_code=303,
    )