# Smart Attendance & Academic Analytics System

> **A complete attendance, timetable, and academic analytics platform for colleges and universities.**  
> *Designed & Developed by **Ronak Agrawal***

---

## 🌟 Executive Overview

**Smart Attendance System** is an end-to-end, multi-tier academic management platform built for universities and higher-education institutions. It eliminates manual paper roll-calls, buddy-punching, and proxy attendance by integrating **dynamic rotating QR codes**, **AI facial recognition with anti-spoofing liveness verification**, and **live administrative updates**.

The platform is built with **four separate role-based portals**, alongside a centralized Python FastAPI engine and a cross-platform React Native mobile kiosk application.

---

## 🏛️ Ecosystem Architecture

```
                                  ┌─────────────────────────────┐
                                  │      Client Applications    │
                                  └──────────────┬──────────────┘
                                                 │
         ┌───────────────────┬───────────────────┼───────────────────┬───────────────────┐
         │ (Port 3000)       │ (Port 3002)       │ (Port 3003)       │ (Port 3001)       │ (Metro 8081)
         ▼                   ▼                   ▼                   ▼                   ▼
  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐    ┌──────────────┐    ┌──────────────┐
  │ Teacher &    │    │ Student      │    │ Department   │    │ Institutional│    │ React Native │
  │ Showcase     │    │ Academic     │    │ HOD Command  │    │ Admin Gov.   │    │ Mobile App   │
  │ Portal       │    │ Portal       │    │ Hub          │    │ Portal       │    │ (Expo Go)    │
  └──────┬───────┘    └──────┬───────┘    └──────┬───────┘    └──────┬───────┘    └──────┬───────┘
         │                   │                   │                   │                   │
         └───────────────────┴───────────────────┼───────────────────┴───────────────────┘
                                                 │ HTTPS / JSON Web Tokens / CORS
                                                 ▼
                                  ┌─────────────────────────────┐
                                  │   Central FastAPI Engine    │
                                  │         (Port 8000)         │
                                  └──────────────┬──────────────┘
                                                 │
                         ┌───────────────────────┴───────────────────────┐
                         ▼                                               ▼
             ┌────────────────────────┐                     ┌────────────────────────┐
             │ SQLite (Dev / Edge WAL)│                     │ PostgreSQL (Production)│
             │     `sql_app.db`       │                     │    Supabase Pooled     │
             └────────────────────────┘                     └────────────────────────┘
```

---

## 🚀 Live Production Deployments & Ports

| Portal / Service | Port | Live Production URL | Primary Target Audience |
| :--- | :--- | :--- | :--- |
| **Central Backend & API Engine** | `8000` | `https://smart-attendance-api-o49f.onrender.com` | REST API, Swagger `/docs`, OpenAPI |
| **Teacher Web & Showcase** | `3000` | [web-frontend-five-gray.vercel.app](https://web-frontend-five-gray.vercel.app) | Faculty, Classroom QR Broadcaster, Roster |
| **Institutional Admin Portal** | `3001` | [admin-portal-eta-lilac.vercel.app](https://admin-portal-eta-lilac.vercel.app) | University Registrar, Deans, Governance |
| **Student Academic Portal** | `3002` | [student-portal-one-ruby.vercel.app](https://student-portal-one-ruby.vercel.app) | Students, Timetable, Grievance, Scans |
| **HOD Department Portal** | `3003` | [hod-portal.vercel.app](https://hod-portal.vercel.app) | Heads of Department, Faculty Substitutions |
| **Mobile Kiosk Application** | `8081` | Expo Metro Bundler | Classroom Tablets & Kiosk Stations |

---

## 🎯 Core Features & Capabilities

### 1. 📱 Dynamic Rotating QR Attendance
- **Anti-Screenshot & Dynamic Rotation:** Teacher broadcasts a 10-second rotating cryptographic QR token.
- **Extended Real-World Grace Margin:** Backend validates JWTs with an expiration window of 180 seconds (3 minutes) to ensure students with camera focus or cellular latency are never locked out.
- **Dual-Scan Deep-Linking:** QR codes encode direct portal URLs (`/scan?token=...`). Students can scan using their native phone camera (iOS Camera / Google Lens) or the built-in in-app scanner.

### 2. 👤 AI Facial Recognition & Anti-Spoofing
- **OpenCV Liveness Verification:** Analyzes webcam frames in real-time (eye-landmark + Laplacian sharpness + face-structure ratio) to prevent photo and screen-playback spoofing. Fails closed on any error.
- **Privacy-Preserving Embeddings (DPDP Act 2023):** 128-d facial vectors are encrypted at rest with AES-128-CBC + HMAC (Fernet) before persistence; zero raw selfie photos are permanently retained (only an 80×80 base64 thumbnail for avatar display).
- **Strict 1-to-1 Bipartite Matching:** Vectorized NumPy distance matrix enforces one student ↔ one face per scan (no duplicate/proxy assignment).

### 3. 🕒 Indian Standard Time (IST / Asia/Kolkata) Native
- All class schedules, timestamps, attendance logs, and date selectors run natively on `Asia/Kolkata` (UTC+05:30), preventing late-night UTC date roll-back glitches.

### 4. 📊 Academic Governance & Analytics
- **Live Classroom Roster:** Real-time check-in stream updates on the faculty console within 2 seconds of scanning (WebSocket `/ws/session/{id}`).
- **Same-Day Grace Corrections Desk:** Teachers can adjust late arrivals or resolve genuine issues on the same academic day before sessions lock.
- **HOD Oversight & Condonation:** Departmental drill-downs, faculty substitution management, duty leaves, and condonations for medical absences.
- **AI Academic Copilot:** Google Gemini–powered advisor + chat (`/timetable/ai-advisor`, `/timetable/ai-chat`) with deterministic local fallback for attendance/bunk math.
- **Push Notifications:** Expo push for attendance confirmations, new grievances, and parent alerts; device-token registry per user.
- **Automated Parent Alerts:** Nightly idempotent cron audit (<75% or 3 consecutive absences) with calendar-freeze on holidays/exam breaks.

---

## 🛠️ Tech Stack

- **Backend:** Python 3.11+, FastAPI, SQLAlchemy 2.0, Pydantic v2, Uvicorn, Jose JWT (access + refresh), OpenCV (Haar cascades + optional ONNX), Passlib (BCrypt), SlowAPI rate limiting, Alembic migrations.
- **Frontend Portals:** Next.js 16.3.4 (App Router), React 19, TypeScript, Tailwind CSS, Framer Motion, Lucide Icons, Html5-Qrcode.
- **Mobile Kiosk:** React Native 0.86 + Expo 57 (expo-camera, expo-haptics, AsyncStorage, NetInfo).
- **Database:** SQLite (WAL mode, NORMAL sync, busy timeout) for local/edge; PostgreSQL (Supabase pooled, bounded pool) for institutional scale; self-healing column migration + hot-path indexes on startup.
- **Realtime & Messaging:** WebSockets (session roster), Expo Push API, Resend + SMTP email (OTP, parent alerts).
- **Cloud Tunneling:** Ngrok dedicated custom domain for secure remote mobile-to-localhost bridging.

---

## ✅ Quality, Testing & CI/CD

- **Test Suite:** `backend/tests/` — 34 pytest cases covering auth, security, biometrics, archive, live features, timetable config, and full A→Z user flows (all passing).
- **CI Pipeline:** `.github/workflows/ci.yml` runs Python bytecode compilation + pytest, and `tsc --noEmit` for all four portals on every push/PR.
- **Lint/Format Config:** `.flake8` + `pyproject.toml` (ruff, line-length 120).
- **Migrations:** Alembic baseline under `backend/alembic/` (`alembic upgrade head`).
- **Error Boundaries:** `error.tsx` present in all four portals.

Run tests locally:
```bash
cd backend
$env:ENVIRONMENT="test"; $env:SECRET_KEY="super_secure_testing_secret_key_32_bytes_long_enterprise_2026!"
venv\Scripts\python -m pytest tests -q
```

---

## ⚡ Quick Start Guide (Windows)

### 1-Click Master Launch (All Services)
Double-click `start_all.bat` in the root folder. This automatically boots:
1. Central FastAPI Backend (Port 8000)
2. Dedicated Ngrok Tunnel
3. Teacher & Showcase Portal (Port 3000)
4. Admin Governance Portal (Port 3001)
5. Student Academic Portal (Port 3002)
6. HOD Department Hub (Port 3003)
7. Mobile Expo Terminal (Port 8081)

### Safe Shutdown
To terminate all background server processes safely, run:
```cmd
stop_all.bat
```

### Manual Individual Commands

#### Central Backend:
```bash
cd backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
```
Interactive API Documentation: `http://localhost:8000/docs`

#### Any Frontend Portal (`web-frontend`, `student-portal`, `admin-portal`, `hod-portal`):
```bash
cd <portal-directory>
npm install
npm run dev -- -p <port>
```

---

## 🔐 Initial Provisioning & Account Access

Default demo passwords are no longer hardcoded for production deploys. Configure `DEFAULT_ADMIN_PASSWORD`, `DEFAULT_HOD_PASSWORD`, `DEFAULT_TEACHER_PASSWORD`, and `DEFAULT_STUDENT_PASSWORD` as secret environment variables (minimum 8 characters), or use OTP password recovery on any portal login screen.

| Role | Email / Identifier | Default Scope |
| :--- | :--- | :--- |
| **Student** | `ronakagrawalmthr@gmail.com` *(or Roll: `2500650100111`)* | Computer Science, Sem 3, Sec C |
| **Teacher** | `teacher@gmail.com` | CSE Department Faculty |
| **HOD** | `hodcse@gmail.com` | Head of Computer Science |
| **Administrator** | `spideronak@gmail.com` | University Registrar & Governance |

---

## 📄 License & Attribution

Developed with ❤️ by **Ronak Agrawal**.  
All rights reserved © 2026.
