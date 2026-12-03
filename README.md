# 🏥 Glaucoma Eye Screening App — Complete Setup Guide

## Project Structure

```
eye_screening_app/
├── backend/                    ← FastAPI Python backend
│   ├── app/
│   │   ├── main.py             ← App entrypoint, seeds DB users
│   │   ├── config.py           ← Environment configuration
│   │   ├── auth/               ← JWT authentication
│   │   ├── database/           ← SQLAlchemy + PostgreSQL
│   │   ├── models/             ← Database ORM models
│   │   ├── ml/
│   │   │   ├── model.py        ← EfficientNet-B3 architecture
│   │   │   ├── ml_service.py   ← Inference + Grad-CAM heatmap
│   │   │   └── best_glaucoma_model_refined.pth  ← Trained weights
│   │   ├── routers/
│   │   │   ├── auth.py         ← Login / token endpoints
│   │   │   ├── patients.py     ← Patient registration / search
│   │   │   ├── visits.py       ← Image upload + AI analysis
│   │   │   └── dashboard.py    ← Stats dashboard
│   │   └── reports/
│   │       └── report_service.py ← ReportLab PDF generation
│   ├── docker-compose.yml      ← PostgreSQL + API services
│   ├── Dockerfile
│   └── requirements.txt
│
└── eye_screening_app/          ← Flutter frontend
    └── lib/
        ├── main.dart           ← App entry, login routing
        ├── services/
        │   └── api_service.dart ← All backend API calls
        └── screens/
            ├── login_screen.dart
            ├── patient_registration_screen.dart
            ├── image_upload_screen.dart
            ├── quality_check_screen.dart
            ├── ai_results_screen.dart
            ├── heatmap_screen.dart
            ├── risk_forecast_screen.dart
            └── referral_report_screen.dart
```

---

## 🚀 Step 1: Start the Backend

### Prerequisites
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) installed and running

### Run Backend
```bash
# From the eye_screening_app/ folder:
cd backend
docker compose up --build -d
```

Or simply double-click **`START_BACKEND.bat`**.

The backend will be available at:
- **API:** http://localhost:8000
- **Swagger Docs:** http://localhost:8000/docs
- **Health Check:** http://localhost:8000/

### Default Login Credentials (auto-seeded on first run)
| Username | Password | Role   |
|----------|----------|--------|
| `doctor` | `password` | Doctor |
| `nurse`  | `password` | Nurse  |
| `admin`  | `password` | Admin  |

---

## 📱 Step 2: Run the Flutter App

### Prerequisites
- [Flutter SDK](https://docs.flutter.dev/get-started/install/windows) installed and added to PATH
- Android Studio or VS Code with Flutter extension

### Install dependencies
```bash
cd eye_screening_app
flutter pub get
```

### Run on Android Emulator
```bash
flutter run
```

> **Note:** For Android Emulator, change the backend URL to `http://10.0.2.2:8000/api` on the Login screen. For a physical device on the same network, use your PC's local IP (e.g. `http://192.168.x.x:8000/api`).

### Run on Windows Desktop
```bash
flutter run -d windows
```

---

## 🔄 End-to-End Screening Workflow

1. **Login** → Enter credentials on Login screen
2. **New Screening** → Tap on dashboard
3. **Patient Registration** → Enter name, age, gender, diabetes duration → API creates patient + visit
4. **Image Upload** → Capture/select Left Eye + Right Eye retinal images → Backend uploads and performs quality check (focus, lighting, clarity)
5. **Quality Check** → View real image quality scores from backend
6. **AI Analysis** → Backend runs EfficientNet-B3 model → Returns glaucoma probability, risk level, referral recommendation
7. **Heatmap** → View Grad-CAM saliency maps showing areas the AI focused on
8. **Risk Forecast** → View per-eye risk bars and patient risk factors
9. **Referral Report** → View full clinical summary + download PDF report

---

## 🛑 Stop the Backend

```bash
cd backend
docker compose down
```

---

## ⚙️ Environment Variables

These are set automatically in `docker-compose.yml`. To customize:

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_URL` | postgres://glaucoma_user:... | PostgreSQL connection |
| `JWT_SECRET` | glaucoma_super_secret_jwt_key_2026 | JWT signing key |
| `UPLOAD_DIR` | /app/data/images | Retinal image storage |
| `REPORT_DIR` | /app/data/reports | Generated PDF reports |
| `MODEL_PATH` | /app/app/ml/best_glaucoma_model_refined.pth | ML model weights |

---

## 🤖 ML Model Details

- **Architecture:** EfficientNet-B3 (PyTorch / torchvision)
- **Classes:** `normal` (0) / `glaucoma` (1)
- **Input:** 224×224 RGB fundus images
- **Preprocessing:** Resize → ToTensor → ImageNet normalization
- **Explainability:** Grad-CAM heatmaps generated per-eye
- **Weights:** `backend/app/ml/best_glaucoma_model_refined.pth`
