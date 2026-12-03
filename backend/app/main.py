from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.config import settings
from app.database.db import engine, Base, SessionLocal, get_db
from app.models.models import User, UserRole
from app.auth.auth_handler import get_password_hash
from app.ml.ml_service import ml_service
from app.routers import auth, patients, visits, dashboard

app = FastAPI(
    title="Glaucoma Eye Screening API Backend",
    description="Production-ready clinical AI eye screening backend with PyTorch classification, OpenCV quality assessment, and ReportLab PDF reporting.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Configure CORS middleware
raw_origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]
allow_all_origins = not raw_origins or "*" in raw_origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if allow_all_origins else raw_origins,
    allow_credentials=not allow_all_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Startup DB initialization & default user seeding
@app.on_event("startup")
def on_startup():
    # Create tables automatically if they do not exist
    Base.metadata.create_all(bind=engine)

    # Safe migration for DR columns on existing databases
    try:
        existing_cols = {col["name"] for col in inspect(engine).get_columns("glaucoma_predictions")}
        missing_columns = [
            ("dr_prediction_class", "VARCHAR(50)"),
            ("dr_probability", "FLOAT"),
            ("dr_confidence", "FLOAT"),
            ("dr_risk_category", "VARCHAR(20)"),
            ("dr_heatmap_path", "VARCHAR(255)"),
        ]
        for col_name, col_type in missing_columns:
            if col_name not in existing_cols:
                with engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE glaucoma_predictions ADD COLUMN {col_name} {col_type}"))
    except Exception as e:
        print(f"Migration note: {e}")

    # Seed default users
    db = SessionLocal()
    try:
        user_count = db.query(User).count()
        if user_count == 0:
            print("No users found. Seeding default roles and credentials...")

            users_to_seed = [
                {
                    "username": "admin",
                    "email": "admin@eyescreening.org",
                    "password": "password",
                    "full_name": "Administrator System",
                    "role": UserRole.ADMIN
                },
                {
                    "username": "doctor",
                    "email": "doctor@eyescreening.org",
                    "password": "password",
                    "full_name": "Dr. Sarah Jenkins",
                    "role": UserRole.DOCTOR
                },
                {
                    "username": "nurse",
                    "email": "nurse@eyescreening.org",
                    "password": "password",
                    "full_name": "Clara Barton, RN",
                    "role": UserRole.NURSE
                }
            ]

            for u in users_to_seed:
                hashed = get_password_hash(u["password"])
                db_user = User(
                    username=u["username"],
                    email=u["email"],
                    hashed_password=hashed,
                    full_name=u["full_name"],
                    role=u["role"]
                )
                db.add(db_user)
            db.commit()
            print("Default users seeded successfully! Logins available: doctor/password, nurse/password, admin/password.")
    except Exception as e:
        print(f"Error seeding default users: {e}")
    finally:
        db.close()


# Include API routers
app.include_router(auth.router, prefix="/api")
app.include_router(patients.router, prefix="/api")
app.include_router(visits.router, prefix="/api")
app.include_router(dashboard.router, prefix="/api")


def _build_health_payload(db: Session):
    db_ok = False
    db_error = None
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception as exc:
        db_error = str(exc)

    static_index = Path(settings.STATIC_DIR) / "index.html"
    payload = {
        "status": "online" if db_ok else "degraded",
        "service": "Glaucoma AI Eye Screening API Backend",
        "version": "1.0.0",
        "database": "connected" if db_ok else f"error: {db_error}",
        "glaucoma_model_loaded": ml_service.model is not None,
        "dr_model_loaded": ml_service.dr_model is not None,
        "cuda_available": str(ml_service.device) != "cpu",
        "web_ui_available": static_index.is_file(),
    }
    return db_ok, payload


@app.get("/api/health", tags=["Health"])
@app.get("/health", tags=["Health"])
def health_check(db: Session = Depends(get_db)):
    db_ok, payload = _build_health_payload(db)
    if not db_ok:
        return JSONResponse(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content=payload)
    return payload


# Serve Flutter Web SPA from STATIC_DIR on the same public URL
STATIC_ROOT = Path(settings.STATIC_DIR).resolve()
NO_CACHE_FILES = {"index.html", "flutter_bootstrap.js", "flutter_service_worker.js", "version.json"}


def _serve_index():
    index_file = STATIC_ROOT / "index.html"
    if index_file.is_file():
        return FileResponse(index_file, headers={"Cache-Control": "no-cache"})
    return None


@app.get("/", include_in_schema=False)
def serve_root(db: Session = Depends(get_db)):
    response = _serve_index()
    if response is not None:
        return response
    _, payload = _build_health_payload(db)
    return payload


@app.get("/{full_path:path}", include_in_schema=False)
def serve_spa_or_static(full_path: str):
    if full_path == "api" or full_path.startswith("api/"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API endpoint not found")

    if STATIC_ROOT.is_dir() and full_path:
        candidate = (STATIC_ROOT / full_path).resolve()
        if candidate.is_relative_to(STATIC_ROOT) and candidate.is_file():
            headers = {"Cache-Control": "no-cache"} if candidate.name in NO_CACHE_FILES else {}
            return FileResponse(candidate, headers=headers)

    response = _serve_index()
    if response is not None:
        return response

    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
