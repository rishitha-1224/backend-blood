# Blood Bank Management & Emergency Response System — Backend API

An asynchronous, enterprise-grade FastAPI backend system for managing blood donation lifecycles, real-time inventory tracking, inter-facility blood transfers, emergency patient requests, and AI-powered medical triage.

---

## 🌟 Key Features & Architectural Changes Made

1. **Async PostgreSQL Integration (`SQLAlchemy` + `asyncpg`)**:
   - Migrated to asynchronous PostgreSQL backend for high-throughput concurrency.
   - Implemented cross-platform `sqlalchemy.types.Uuid(as_uuid=True)` for seamless database compatibility.

2. **Universal Dual-Format Authentication (`/api/v1/auth/login`)**:
   - Enhanced the login handler to support **both** `application/x-www-form-urlencoded` (OAuth2 standard form-data for Swagger UI) and `application/json` (modern frontend SPA payloads accepting `email` or `username`).

3. **Donor Self-Service Scoping (`/api/v1/donations`)**:
   - Updated `GET /api/v1/donations` so users with the `DONOR` role can view their own donation history without needing to supply internal UUID parameters.
   - Added explicit endpoint routes `@router.get("/my")` and `@router.get("/me")`.

4. **Deep ORM Eager-Loading Fix (`/api/v1/transfers`)**:
   - Preloaded nested ORM relationships (`selectinload` for `BloodUnit.blood_group` and `BloodUnit.blood_component`) to eliminate `MissingGreenlet` serialization errors during transfer creation and detail views.

5. **Comprehensive Automated Test Suite**:
   - Added 23 full-lifecycle integration tests covering auth, donor profiles, blood requests, AI triage, inventory transfers, and privacy scoping.

---

## 📋 Prerequisites

Before running the backend server, ensure you have the following installed on your machine:

- **Python**: `3.10` or higher (3.11/3.12/3.14 recommended)
- **PostgreSQL**: Version 14 or higher running locally or accessible via network.
- **Git**: For version control.

---

## 🚀 Quick Start Guide for Teammates

Follow these step-by-step instructions after cloning the repository.

### 1. Clone the Repository

```bash
git clone https://github.com/s-u-b-b-u/backend-blood.git
cd backend-blood
```

---

### 2. Create and Activate Virtual Environment

#### 🪟 Windows (PowerShell)
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

#### 🪟 Windows (Command Prompt `cmd.exe`)
```cmd
python -m venv venv
.\venv\Scripts\activate.bat
```

#### 🐧 Linux / 🍎 macOS
```bash
python3 -m venv venv
source venv/bin/activate
```

---

### 3. Install Dependencies

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

---

### 4. Configure Environment Variables (`.env`)

Copy the provided `.env.example` file to create your local `.env` configuration file:

#### 🪟 Windows (PowerShell)
```powershell
Copy-Item .env.example .env
```

#### 🐧 Linux / 🍎 macOS / Windows (Git Bash)
```bash
cp .env.example .env
```

#### ⚠️ Important Environment Variables to Check / Update:
Open `.env` in your text editor and update the following settings:

| Variable | Required Change | Description |
| :--- | :--- | :--- |
| **`DATABASE_URL`** | ✏️ **MUST UPDATE** | PostgreSQL connection string format: `postgresql+asyncpg://<username>:<password>@<host>:<port>/<dbname>` (e.g. `postgresql+asyncpg://postgres:postgres@localhost:5432/blood_mngmnt`) |
| **`JWT_SECRET_KEY`** | 🔒 Recommended | Random 32-byte secret key for signing JWT tokens. |
| **`INITIAL_ADMIN_EMAIL`** | Default: `admin@bloodlink.org` | Initial seeded admin email. |
| **`INITIAL_ADMIN_PASSWORD`** | Default: `AdminSecurePassword123!` | Initial seeded admin password. |
| **`CORS_ORIGINS`** | Default: `http://localhost:3000,http://localhost:5173` | Allowed frontend origins. |
| **`ANTHROPIC_API_KEY`** | Optional | API key for Anthropic Claude AI triage. |

---

### 5. Setup PostgreSQL Database & Run Migrations

1. Ensure your PostgreSQL service is running.
2. Create a PostgreSQL database named `blood_mngmnt` (or matching your `DATABASE_URL`):

   **Using `psql` command line:**
   ```sql
   CREATE DATABASE blood_mngmnt;
   ```

3. Run database migrations to construct tables and schemas:
   ```bash
   alembic upgrade head
   ```

---

### 6. Run the FastAPI Development Server

Start Uvicorn with auto-reload:

```bash
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Once started, access the backend endpoints:
- 🟢 **Health Check**: [http://localhost:8000/health](http://localhost:8000/health)
- 📑 **Interactive API Docs (Swagger UI)**: [http://localhost:8000/docs](http://localhost:8000/docs)
- 📑 **Alternative API Docs (ReDoc)**: [http://localhost:8000/redoc](http://localhost:8000/redoc)

---

### 7. Run Test Suite (Optional)

To execute all automated tests and verify database connectivity:

```bash
pytest
```

---

## ⚙️ Environment Configuration Reference (`.env.example`)

```env
# Server Configuration
PORT=8000
DEBUG=true

# Database Configuration
DATABASE_URL=postgresql+asyncpg://postgres:postgres@127.0.0.1:5432/blood_mngmnt

# Security & JWT Configuration
JWT_SECRET_KEY=change_this_to_a_secure_random_32_byte_hex_string
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=30
REFRESH_TOKEN_EXPIRE_DAYS=7

# CORS Configuration
CORS_ORIGINS=http://localhost:3000,http://localhost:5173,http://127.0.0.1:3000,http://127.0.0.1:5173

# Admin Credentials
INITIAL_ADMIN_EMAIL=admin@bloodlink.org
INITIAL_ADMIN_PASSWORD=AdminSecurePassword123!

# AI Triage Key (Optional)
ANTHROPIC_API_KEY=your_anthropic_api_key_here
```

---

## 🛠️ Project Structure

```
backend/
├── app/
│   ├── api/          # API v1 routes (auth, donors, donations, blood_requests, inventory, transfers, etc.)
│   ├── core/         # Security, exceptions, configuration & dependencies
│   ├── db/           # Session management & database connection
│   ├── models/       # SQLAlchemy ORM models
│   ├── schemas/      # Pydantic schemas / request & response models
│   └── services/     # Business logic & domain services
├── alembic/          # Database migration scripts
├── tests/            # Automated pytest suite
├── .env.example      # Environment template file
├── alembic.ini       # Migration configuration
├── pytest.ini        # Pytest configuration
├── requirements.txt  # Project python dependencies
└── README.md         # Project documentation
```
