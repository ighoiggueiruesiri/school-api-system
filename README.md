# School Management API

The backend for **Giant Step Academy**: one API for the school office, teachers and parents. It covers admissions, classes and terms, daily attendance, invoices and payments, expenses, academic reports, announcements and parent inquiries, with every request recorded in an audit log.

**236 automated tests** · Swagger docs at `/api/docs/`

## Who uses it

| Role | What they can do |
|---|---|
| **Admin** | Everything, including users, finance and audit logs |
| **Editor** | Manage content such as announcements |
| **Teacher** | Take attendance, write and publish academic reports, set assignments |
| **Non-academic staff** | Staff access without academic permissions |
| **Parent** | See their own children (`/students/mine/`), reports, invoices and announcements |

## Modules

- **Academic**: classrooms, terms (with `/terms/current/`), students (with per-student attendance summary), bulk attendance taking, assignments, academic reports with a publish step.
- **Finance**: invoices (with summary), payments, credit notes, expenditures (with summary).
- **Communication**: announcements with PDF attachments and downloads, parent inquiries.
- **System**: audit logs (with summary) and a health check.

## Engineering highlights

- **Audit log middleware**: writes one record per API call with user, IP (from `X-Forwarded-For`), action, status and, for any 4xx/5xx, the full error detail. Passwords and tokens are masked as `***`. It never blocks or breaks a request.
- **JWT auth with rotation**: 8-hour access tokens, 7-day refresh tokens, rotation with blacklisting, and logout that revokes the refresh token.
- **Rate limiting**: 30/min anonymous, 120/min authenticated, 5/min on login and register.
- **Versioned caching**: cache keys carry a per-resource version; any write bumps the version, so stale reads disappear without hunting down keys. Redis in production.
- **File handling**: phone photos (often 6–12 MB) are compressed to roughly 80 KB with Pillow; uploaded PDFs are validated and losslessly optimised with pikepdf, then stored on Supabase Storage.
- **Pagination** on every list endpoint, and **OpenAPI docs** generated with drf-spectacular.

## API

Base path: `/api/`

| Area | Endpoints |
|---|---|
| Auth | `login/` · `register/` · `logout/` · `token/refresh/` · `me/` |
| People | `users/` · `students/` · `students/mine/` · `students/{id}/attendance-summary/` |
| Academic | `classrooms/` · `terms/` · `terms/current/` · `attendance/` · `attendance/bulk/` · `assignments/` · `reports/` · `reports/{id}/publish/` |
| Finance | `invoices/` · `invoices/summary/` · `payments/` · `credit-notes/` · `expenditures/` · `expenditures/summary/` |
| Communication | `announcements/` · `announcements/{id}/download/` · `inquiries/` |
| System | `audit-logs/` · `audit-logs/summary/` · health check at the root |

Full schemas: **`/api/docs/`** (Swagger UI).

## Stack

Python · Django 5.1 · Django REST Framework · Simple JWT · PostgreSQL · Redis · drf-spectacular · Pillow · pikepdf · Supabase Storage · WhiteNoise · Gunicorn

## Run it locally

```bash
python -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                # set SECRET_KEY and DATABASE_URL
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Then open http://127.0.0.1:8000/api/docs/

Production: `gunicorn gsa.wsgi:application`

A step-by-step walkthrough of every endpoint is in [TESTING_GUIDE.md](TESTING_GUIDE.md).

## Tests

Set `DATABASE_URL_TEST` in `.env` to a separate PostgreSQL database, then:

```bash
python manage.py test school
```

Tests cover authentication, users, students, classrooms, terms, attendance, invoices, payments, credit notes, expenditures, reports, announcements, inquiries, audit logs and the health check.

---

Built by [Iruesiri Igho-Iggue](https://github.com/ighoiggueiruesiri) · [Portfolio](https://www.resourcexity.com/portfolio)
