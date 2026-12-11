import os
import sys
import secrets
from pathlib import Path
from datetime import datetime, timedelta

# Ensure backend root is in python path
backend_dir = Path(__file__).resolve().parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

import models
import database
import security


def _resolve_bootstrap_password(env_name: str, dev_fallback: str) -> str:
    """Resolve account password from env; never use hardcoded predictable defaults in production."""
    configured = (os.getenv(env_name) or "").strip()
    if configured:
        if len(configured) < 8:
            raise ValueError(f"{env_name} must be at least 8 characters long.")
        return configured
    env_mode = os.getenv("ENVIRONMENT", "development").strip().lower()
    if env_mode in ("production", "prod", "staging") and os.getenv("ENABLE_DEMO_SEED", "").strip().lower() not in ("true", "1", "yes"):
        return secrets.token_urlsafe(14)
    return dev_fallback

def seed_database_defaults():
    env_mode = os.getenv("ENVIRONMENT", "development").strip().lower()
    if env_mode in ("production", "prod", "staging") and os.getenv("ENABLE_DEMO_SEED", "").strip().lower() not in ("true", "1", "yes"):
        print(" [SEED] Refusing to inject demo students/attendance in production. Set ENABLE_DEMO_SEED=true to override.")
        return
    db = next(database.get_db())
    try:
        # 1. System Settings & Day-0 Initialization
        admin_exists = db.query(models.User).filter(models.User.role == models.RoleEnum.admin).first() is not None
        env_setup = os.getenv("SETUP_COMPLETED")
        if env_setup is not None:
            is_completed = env_setup.strip().lower()
        else:
            is_completed = "true" if admin_exists else "false"

        settings_map = {
            "is_setup_completed": is_completed,
            "institution_name": "Apex Institute of Technology & Engineering",
            "admin_name": "Director of Academic Affairs",
            "admin_email": "spideronak@gmail.com"
        }
        for key, val in settings_map.items():
            row = db.query(models.SystemSetting).filter(models.SystemSetting.key == key).first()
            if not row:
                db.add(models.SystemSetting(key=key, value=val))
        db.commit()

        # 2. Master Admin Account
        admin_pwd = _resolve_bootstrap_password("DEFAULT_ADMIN_PASSWORD", "Admin@2026!#")
        admin = db.query(models.User).filter(models.User.email == "spideronak@gmail.com").first()
        if not admin:
            admin = models.User(
                email="spideronak@gmail.com",
                hashed_password=security.get_password_hash(admin_pwd),
                role=models.RoleEnum.admin,
                is_active=True
            )
            db.add(admin)
            db.commit()
            print(" [SEED] Master Admin created: spideronak@gmail.com")

        # 3. HOD (Head of Department) Account (canonical email unified with bootstrap)
        hod_pwd = _resolve_bootstrap_password("DEFAULT_HOD_PASSWORD", "Hod@2026!#")
        hod = db.query(models.User).filter(models.User.email == "hodcse@gmail.com").first()
        if not hod:
            hod = models.User(
                email="hodcse@gmail.com",
                hashed_password=security.get_password_hash(hod_pwd),
                role=models.RoleEnum.hod,
                is_active=True
            )
            db.add(hod)
            db.commit()
            db.refresh(hod)
            print(" [SEED] HOD Account created: hodcse@gmail.com")

        # Link HOD TeacherProfile
        hod_prof = db.query(models.TeacherProfile).filter(models.TeacherProfile.user_id == hod.id).first()
        if not hod_prof:
            hod_prof = models.TeacherProfile(
                user_id=hod.id,
                full_name="Dr. Rajesh Mehta",
                department="Computer Science & Engineering",
                phone_number="+91 98345 67890"
            )
            db.add(hod_prof)
            db.commit()
            print(" [SEED] HOD Teacher Profile linked: Dr. Rajesh Mehta (CSE)")
        else:
            hod_prof.full_name = "Dr. Rajesh Mehta"
            hod_prof.phone_number = "+91 98345 67890"
            hod_prof.department = "Computer Science & Engineering"
            db.commit()

        # 4. Faculty / Teacher Account
        fac_pwd = _resolve_bootstrap_password("DEFAULT_TEACHER_PASSWORD", "Teacher@2026!")
        faculty = db.query(models.User).filter(models.User.email == "teacher@gmail.com").first()
        if not faculty:
            faculty = models.User(
                email="teacher@gmail.com",
                hashed_password=security.get_password_hash(fac_pwd),
                role=models.RoleEnum.teacher,
                is_active=True
            )
            db.add(faculty)
            db.commit()
            db.refresh(faculty)
            print(" [SEED] Faculty Account created: teacher@gmail.com")

        # Link TeacherProfile
        teacher_prof = db.query(models.TeacherProfile).filter(models.TeacherProfile.user_id == faculty.id).first()
        if not teacher_prof:
            teacher_prof = models.TeacherProfile(
                user_id=faculty.id,
                full_name="Dr. Vikram Sharma",
                department="Computer Science & Engineering",
                phone_number="+91 98234 56789"
            )
            db.add(teacher_prof)
            db.commit()
            print(" [SEED] Teacher Profile linked: Dr. Vikram Sharma (CSE)")
        else:
            teacher_prof.full_name = "Dr. Vikram Sharma"
            teacher_prof.phone_number = "+91 98234 56789"
            teacher_prof.department = "Computer Science & Engineering"
            db.commit()

        # 5. Primary Demo Student Account
        student_pwd = _resolve_bootstrap_password("DEFAULT_STUDENT_PASSWORD", "Student@2026!")
        student1 = db.query(models.User).filter(models.User.email == "ronakagrawalmthr@gmail.com").first()
        if not student1:
            student1 = models.User(
                email="ronakagrawalmthr@gmail.com",
                hashed_password=security.get_password_hash(student_pwd),
                role=models.RoleEnum.student,
                is_active=True
            )
            db.add(student1)
            db.commit()
            db.refresh(student1)

        sp1 = db.query(models.StudentProfile).filter(models.StudentProfile.roll_number == "2500650100111").first()
        if not sp1:
            sp1 = models.StudentProfile(
                user_id=student1.id,
                full_name="Ronak Agrawal",
                roll_number="2500650100111",
                branch="Computer Science",
                semester=3,
                section="C",
                sub_batch="C1",
                biometric_consent=True,
                phone="+91 94123 45678",
                emergency_contact="+91 94123 45679",
                parent_email="parents.aditya@college.edu"
            )
            db.add(sp1)
            db.commit()
            print(" [SEED] Student Profile (Ronak Agrawal) initialized")
        else:
            if not sp1.user_id:
                sp1.user_id = student1.id
            db.commit()

        # 6. Secondary Student: Aarav Sharma (CS2023002)
        student2 = db.query(models.User).filter(models.User.email == "aarav.sharma@college.edu").first()
        if not student2:
            student2 = models.User(
                email="aarav.sharma@college.edu",
                hashed_password=security.get_password_hash(student_pwd),
                role=models.RoleEnum.student,
                is_active=True
            )
            db.add(student2)
            db.commit()
            db.refresh(student2)

        sp2 = db.query(models.StudentProfile).filter(models.StudentProfile.roll_number == "CS2023002").first()
        if not sp2:
            sp2 = models.StudentProfile(
                user_id=student2.id,
                full_name="Aarav Sharma",
                roll_number="CS2023002",
                branch="Computer Science & Engineering",
                semester=3,
                section="C",
                phone="+91 98123 45670",
                emergency_contact="+91 98123 45671",
                parent_email="guardian.sharma@gmail.com"
            )
            db.add(sp2)
            db.commit()
            print(" [SEED] Student Profile (Aarav Sharma) initialized")
        else:
            sp2.phone = sp2.phone or "+91 98123 45670"
            sp2.parent_email = sp2.parent_email or "guardian.sharma@gmail.com"
            db.commit()

        # 7. Seed Curriculum Subjects
        curriculum = [
            ("CS301", "Data Structures & Algorithms", "Computer Science & Engineering", 3),
            ("CS302", "Database Management Systems", "Computer Science & Engineering", 3),
            ("CS303", "Computer Organization & Architecture", "Computer Science & Engineering", 3),
            ("CS304", "Discrete Mathematical Structures", "Computer Science & Engineering", 3),
            ("CS305", "Object-Oriented Programming with Java", "Computer Science & Engineering", 3),
        ]
        for code, name, branch, sem in curriculum:
            sub = db.query(models.Subject).filter(models.Subject.code == code).first()
            if not sub:
                db.add(models.Subject(code=code, name=name, branch=branch, semester=sem))
        db.commit()
        print(" [SEED] Curriculum Subjects verified")

        # 8. Timetable: No fake/sample slots are auto-injected (zero-mock production policy).
        # Administrators populate the real timetable via the portal or CSV import.

        # 9. Seed Official 2026 Academic Holidays
        holidays_2026 = [
            ("Republic Day", "2026-01-26", "National Holiday - Constitution of India Commemoration"),
            ("Holi Festival", "2026-03-04", "Institutional Holiday - Festival of Colors"),
            ("Eid-ul-Fitr", "2026-03-21", "Gazetted Academic Holiday"),
            ("Dr. B.R. Ambedkar Jayanti", "2026-04-14", "National Holiday commemorating Dr. B.R. Ambedkar"),
            ("Maharashtra Day / Labour Day", "2026-05-01", "Institutional Non-Instructional Day"),
            ("Independence Day", "2026-08-15", "National Celebration & University Flag Hoisting"),
            ("Raksha Bandhan", "2026-08-27", "Institutional Cultural Holiday"),
            ("Janmashtami", "2026-09-04", "Academic Holiday"),
            ("Mahatma Gandhi Jayanti", "2026-10-02", "National Non-Instructional Holiday"),
            ("Dussehra (Vijayadashami)", "2026-10-20", "Festival Recess"),
            ("Diwali (Deepavali Break)", "2026-10-24", "Festival of Lights - Academic Recess (No Classes)"),
            ("Govardhan Puja", "2026-10-25", "Diwali Extended Recess"),
            ("Bhai Dooj", "2026-10-26", "Festival Recess"),
            ("Guru Nanak Jayanti", "2026-11-04", "Gazetted Institutional Holiday"),
            ("Christmas Day", "2026-12-25", "Gazetted Academic Holiday"),
            ("Winter Recess Begins", "2026-12-28", "Semester End Winter Break"),
            ("New Year's Eve Recess", "2026-12-31", "Winter Break")
        ]
        for title, dt, desc in holidays_2026:
            exists = db.query(models.Holiday).filter(models.Holiday.date == dt).first()
            if not exists:
                db.add(models.Holiday(
                    title=title,
                    date=dt,
                    department="all",
                    description=desc,
                    created_by="Registrar Office"
                ))
        db.commit()
        print(" [SEED] Official 2026 Academic Holidays verified")

        # 10. Seed Realistic Daytime Academic Sessions & Attendance Records if empty
        existing_logs = db.query(models.AttendanceLog).count()
        if existing_logs < 5 and sp1:
            sub_dsa = db.query(models.Subject).filter(models.Subject.code == "CS301").first()
            sub_dbms = db.query(models.Subject).filter(models.Subject.code == "CS302").first()
            sub_coa = db.query(models.Subject).filter(models.Subject.code == "CS303").first()
            
            # Realistic daytime college lecture hours (09:30 AM - 03:30 PM) across November 2026
            session_dates = [
                (datetime(2026, 11, 16, 9, 30), sub_dsa, "Dr. Vikram Sharma"),
                (datetime(2026, 11, 17, 10, 15), sub_dbms, "Dr. Durga Pooja"),
                (datetime(2026, 11, 18, 11, 30), sub_coa, "Dr. Rajesh Mehta"),
                (datetime(2026, 11, 19, 9, 30), sub_dsa, "Dr. Vikram Sharma"),
                (datetime(2026, 11, 20, 10, 15), sub_dbms, "Dr. Durga Pooja"),
                (datetime(2026, 11, 23, 11, 30), sub_coa, "Dr. Rajesh Mehta"),
                (datetime(2026, 11, 24, 9, 30), sub_dsa, "Dr. Vikram Sharma"),
                (datetime(2026, 11, 25, 10, 15), sub_dbms, "Dr. Durga Pooja"),
                (datetime(2026, 11, 26, 11, 30), sub_coa, "Dr. Rajesh Mehta"),
                (datetime(2026, 11, 27, 14, 0), sub_dsa, "Dr. Vikram Sharma"),
            ]
            
            for i, (dt, subj, prof_name) in enumerate(session_dates):
                prof = db.query(models.TeacherProfile).filter(models.TeacherProfile.full_name == prof_name).first()
                sess = models.AcademicSession(
                    teacher_id=prof.id if prof else (teacher_prof.id if teacher_prof else None),
                    subject_id=subj.id if subj else None,
                    session_type=models.SessionType.lecture,
                    start_time=dt,
                    end_time=dt + timedelta(hours=1),
                    branch="Computer Science & Engineering",
                    semester=3,
                    section="C",
                    conducted_by_name=prof_name
                )
                db.add(sess)
                db.commit()
                db.refresh(sess)

                # Primary Student (Ronak Agrawal): 90% Attendance (Safe Standing)
                r_present = (i != 4) # Absent only on Nov 20
                log1 = models.AttendanceLog(
                    session_id=sess.id,
                    student_id=sp1.id,
                    timestamp=dt + timedelta(minutes=5),
                    is_present=r_present,
                    status_tag="PRESENT" if r_present else "ABSENT",
                    confidence_score=98.8 if r_present else None
                )
                db.add(log1)

                # Secondary Student (Aarav Sharma): 70% Attendance (Defaulter Advisory)
                if sp2:
                    a_present = (i not in [2, 5, 8])
                    log2 = models.AttendanceLog(
                        session_id=sess.id,
                        student_id=sp2.id,
                        timestamp=dt + timedelta(minutes=7),
                        is_present=a_present,
                        status_tag="PRESENT" if a_present else "ABSENT",
                        confidence_score=97.5 if a_present else None
                    )
                    db.add(log2)

            db.commit()
            print(" [SEED] Realistic November Daytime Academic Sessions & Verified Turnouts Seeded")

        print(" [SUCCESS] System defaults seeding complete.")
    finally:
        db.close()

def bootstrap_cloud_core_accounts():
    """
    Zero-User Cloud Bootstrap:
    Runs safely at startup only when the database has 0 user accounts (e.g. fresh ephemeral
    cloud container or empty database). Provisions the real core accounts using the
    deployment's configured DEFAULT_*_PASSWORD environment variables without injecting
    dummy/fake students or fake attendance records.
    """
    if os.getenv("AUTO_SEED_CORE_USERS", "true").strip().lower() not in ("true", "1", "yes"):
        return

    db = next(database.get_db())
    try:
        if db.query(models.User).count() > 0:
            return

        admin_pwd = _resolve_bootstrap_password("DEFAULT_ADMIN_PASSWORD", "Admin@2026!#")
        hod_pwd = _resolve_bootstrap_password("DEFAULT_HOD_PASSWORD", "Hod@2026!#")
        teacher_pwd = _resolve_bootstrap_password("DEFAULT_TEACHER_PASSWORD", "Teacher@2026!")
        student_pwd = _resolve_bootstrap_password("DEFAULT_STUDENT_PASSWORD", "Student@2026!")

        settings_map = {
            "is_setup_completed": "true",
            "institution_name": os.getenv("INSTITUTION_NAME", "Apex Institute of Technology & Engineering"),
            "admin_name": "Ronak Agrawal",
            "admin_email": "spideronak@gmail.com",
        }
        for key, val in settings_map.items():
            row = db.query(models.SystemSetting).filter(models.SystemSetting.key == key).first()
            if not row:
                db.add(models.SystemSetting(key=key, value=val))
            else:
                row.value = val

        admin_user = models.User(
            email="spideronak@gmail.com",
            hashed_password=security.get_password_hash(admin_pwd),
            role=models.RoleEnum.admin,
            is_active=True,
            is_verified=True,
        )
        hod_user = models.User(
            email="hodcse@gmail.com",
            hashed_password=security.get_password_hash(hod_pwd),
            role=models.RoleEnum.hod,
            is_active=True,
            is_verified=True,
        )
        teacher_user = models.User(
            email="teacher@gmail.com",
            hashed_password=security.get_password_hash(teacher_pwd),
            role=models.RoleEnum.teacher,
            is_active=True,
            is_verified=True,
        )
        student_user = models.User(
            email="ronakagrawalmthr@gmail.com",
            hashed_password=security.get_password_hash(student_pwd),
            role=models.RoleEnum.student,
            is_active=True,
            is_verified=True,
        )
        db.add_all([admin_user, hod_user, teacher_user, student_user])
        db.flush()

        hod_prof = models.TeacherProfile(
            user_id=hod_user.id,
            full_name="Dr. Rajesh Mehta",
            department="Computer Science",
        )
        teacher_prof = models.TeacherProfile(
            user_id=teacher_user.id,
            full_name="Dr. Vikram Sharma",
            department="Computer Science",
        )
        faculty_pooja = models.TeacherProfile(
            user_id=None,
            full_name="Dr. Durga Pooja",
            department="Computer Science",
        )
        faculty_sunita = models.TeacherProfile(
            user_id=None,
            full_name="Prof. Sunita Rao",
            department="Computer Science",
        )
        faculty_verma = models.TeacherProfile(
            user_id=None,
            full_name="Dr. A.K. Verma",
            department="Computer Science",
        )
        student_prof = models.StudentProfile(
            user_id=student_user.id,
            full_name="Ronak Agrawal",
            roll_number="2500650100111",
            branch="Computer Science",
            semester=3,
            section="C",
            sub_batch="C1",
            biometric_consent=True,
        )
        db.add_all([hod_prof, teacher_prof, faculty_pooja, faculty_sunita, faculty_verma, student_prof])
        db.flush()

        faculty_roster = [teacher_prof, faculty_pooja, faculty_sunita, hod_prof, faculty_verma]

        if db.query(models.Subject).count() == 0:
            curriculum = [
                ("CS301", "Data Structures & Algorithms", "Computer Science", 3),
                ("CS302", "Database Management Systems", "Computer Science", 3),
                ("CS303", "Operating Systems", "Computer Science", 3),
                ("CS304", "Computer Organization & Architecture", "Computer Science", 3),
                ("CS305", "Discrete Mathematical Structures", "Computer Science", 3),
            ]
            subjects = []
            for code, name, branch, sem in curriculum:
                sub = models.Subject(code=code, name=name, branch=branch, semester=sem)
                db.add(sub)
                subjects.append(sub)
            db.flush()

            if db.query(models.TimetableSlot).count() == 0 and subjects:
                days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
                times = [
                    ("09:00 AM", "10:00 AM"),
                    ("10:00 AM", "11:00 AM"),
                    ("11:15 AM", "12:15 PM"),
                    ("01:15 PM", "02:15 PM"),
                ]
                for d_idx, day_name in enumerate(days):
                    for s_idx, (st, et) in enumerate(times):
                        subj_idx = (d_idx + s_idx) % len(subjects)
                        subj = subjects[subj_idx]
                        assigned_faculty = faculty_roster[subj_idx % len(faculty_roster)]
                        db.add(models.TimetableSlot(
                            branch="Computer Science",
                            semester=3,
                            section="C",
                            day_of_week=day_name,
                            slot_index=s_idx + 1,
                            start_time=st,
                            end_time=et,
                            subject_id=subj.id,
                            teacher_id=assigned_faculty.id if assigned_faculty else teacher_prof.id,
                            custom_teacher_name=assigned_faculty.full_name if assigned_faculty else "Dr. Vikram Sharma",
                            room_number=f"LH-{301 + s_idx}",
                            session_type="lecture",
                            sub_batch="All",
                        ))

        if db.query(models.Holiday).count() == 0:
            db.add_all([
                models.Holiday(title="Republic Day", date="2026-01-26", department="all", created_by="Registrar Office"),
                models.Holiday(title="Independence Day", date="2026-08-15", department="all", created_by="Registrar Office"),
                models.Holiday(title="Mahatma Gandhi Jayanti", date="2026-10-02", department="all", created_by="Registrar Office"),
                models.Holiday(title="Christmas Day", date="2026-12-25", department="all", created_by="Registrar Office"),
            ])

        db.commit()
        print(" [BOOTSTRAP] Cloud core accounts initialized (Admin, HOD, Teacher, Student).")
    except Exception as e:
        db.rollback()
        print(f" [BOOTSTRAP] Note: {e}")
    finally:
        db.close()


if __name__ == "__main__":
    seed_database_defaults()
