"""Department scoping + seeding helpers extracted from management.py.

Kept dependency-light (models + academic_config cache invalidation only) so
management.py can import them back without circularity.
"""

import time
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

try:
    from .. import models
    from ..academic_config import invalidate_department_cache
except (ImportError, ValueError):
    import models
    try:
        from academic_config import invalidate_department_cache
    except (ImportError, ValueError):
        def invalidate_department_cache():
            pass


def verify_hod_or_admin(current_user: models.User):
    if current_user.role not in [models.RoleEnum.admin, models.RoleEnum.hod]:
        raise HTTPException(status_code=403, detail="Not authorized.")

def verify_admin(current_user: models.User):
    if current_user.role != models.RoleEnum.admin:
        raise HTTPException(status_code=403, detail="College Administrator privilege required.")

def get_user_department_scope(current_user: models.User, db: Optional[Session] = None) -> Optional[str]:
    """
    Department Isolation & Role-Based Access Control:
    - College Administrator (Principal/Director): None (Full access to all college branches)
    - Department HOD: Strictly their own department (e.g. 'Computer Science & Engineering', 'Civil', etc.)
    """
    if current_user.role == models.RoleEnum.admin:
        return None
    if current_user.role == models.RoleEnum.hod:
        if current_user.teacher_profile and current_user.teacher_profile.department:
            return current_user.teacher_profile.department
        if db:
            prof = db.query(models.TeacherProfile).filter(models.TeacherProfile.user_id == current_user.id).first()
            if prof and prof.department:
                return prof.department
            # Fallback: check Department model by HOD email
            d = db.query(models.Department).filter(func.lower(models.Department.hod_email) == current_user.email.lower()).first()
            if d and d.name:
                return d.name
        # STRICT SECURITY: An unassigned HOD must NEVER receive global admin scope (None)
        return "__UNASSIGNED_HOD__"
    return "__UNAUTHORIZED_SCOPE__"


PALETTES = [
    ("from-indigo-500 to-blue-600", "text-indigo-400", "border-indigo-500/30"),
    ("from-fuchsia-500 to-pink-600", "text-fuchsia-400", "border-fuchsia-500/30"),
    ("from-teal-500 to-emerald-600", "text-teal-400", "border-teal-500/30"),
    ("from-orange-500 to-amber-600", "text-orange-400", "border-orange-500/30"),
    ("from-violet-500 to-purple-600", "text-violet-400", "border-violet-500/30"),
    ("from-emerald-500 to-teal-600", "text-emerald-400", "border-emerald-500/30"),
]

_DEPT_SEED_LAST_CHECK_TS = 0.0


def ensure_departments_seeded(db: Session):
    """Auto-seeds default departments into the database if the table is empty.

    Throttled: at most one check per process per 5 minutes (the unthrottled
    COUNT query ran on every departments-summary request).
    """
    global _DEPT_SEED_LAST_CHECK_TS
    now_ts = time.time()
    if now_ts - _DEPT_SEED_LAST_CHECK_TS < 300:
        return
    _DEPT_SEED_LAST_CHECK_TS = now_ts
    count = db.query(models.Department).count()
    if count > 0:
        return

    # Check existing data in profiles via single UNION query
    q_st = db.query(models.StudentProfile.branch).filter(models.StudentProfile.branch.isnot(None)).distinct()
    q_tc = db.query(models.TeacherProfile.department).filter(models.TeacherProfile.department.isnot(None)).distinct()
    discovered = {r[0].strip() for r in q_st.union(q_tc).all() if r[0] and r[0].strip()}

    # Add standard engineering branches if empty
    default_branches = [
        ("Computer Science & Engineering", "CSE", "UG", 4, 8, "", "from-emerald-500 to-teal-600"),
        ("Information Technology", "IT", "UG", 4, 8, "", "from-cyan-500 to-blue-600"),
        ("Electronics & Communication", "ECE", "UG", 4, 8, "", "from-amber-500 to-orange-600"),
        ("Mechanical Engineering", "MECH", "UG", 4, 8, "", "from-rose-500 to-red-600"),
        ("Civil Engineering", "CIVIL", "UG", 4, 8, "", "from-yellow-500 to-amber-600"),
        ("Electrical Engineering", "EE", "UG", 4, 8, "", "from-violet-500 to-purple-600")
    ]

    for name, code, deg_type, years, sems, rank, color in default_branches:
        existing = db.query(models.Department).filter(
            or_(models.Department.name.ilike(name), models.Department.code.ilike(code))
        ).first()
        if not existing:
            dept = models.Department(
                name=name,
                code=code,
                degree_type=deg_type,
                duration_years=years,
                total_semesters=sems,
                rank=rank,
                color=color
            )
            db.add(dept)

    # Also add any discovered branch that wasn't covered above
    db.flush()
    for branch_name in discovered:
        existing = db.query(models.Department).filter(
            or_(models.Department.name.ilike(branch_name), models.Department.code.ilike(branch_name))
        ).first()
        if not existing:
            # Generate short code
            words = [w for w in branch_name.replace("&", "").split() if w]
            code = "".join([w[0] for w in words]).upper()[:6] if words else "GEN"
            dept = models.Department(
                name=branch_name,
                code=code,
                degree_type="UG",
                duration_years=4,
                total_semesters=8,
                rank="",
                color="from-indigo-500 to-blue-600"
            )
            db.add(dept)

    try:
        db.commit()
        invalidate_department_cache()
    except Exception:
        db.rollback()
