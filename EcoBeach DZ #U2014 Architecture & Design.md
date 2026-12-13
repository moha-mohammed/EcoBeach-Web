# EcoBeach DZ — Architecture & Design

## Design
Reuse the supplied French mobile UI, not a generic dashboard. Keep its deep-ocean blue, cyan and green accents, rounded cards, Syne display face and DM Sans body face. The desktop machine view is a calm high-contrast kiosk: oversized QR and status first, counters second, live camera preview only after connection. Preserve the wave/recycling motif and use restrained motion for state transitions. Voice: practical, encouraging French microcopy (e.g. « Scannez pour commencer » and « Votre geste compte »). Brand essence: a friendly, local recycling companion for Algerian beaches—clear, optimistic, useful.

## Architecture
One Python Flask server serves the supplied `templates/index.html` on `/`, a kiosk page on `/machine`, REST APIs, and Flask-SocketIO rooms. `ecobeach/camera.py` owns optional OpenCV capture and Ultralytics tracking. `ecobeach/store.py` provides transactional local SQLite for DEMO_MODE and a Firestore adapter when Firebase Admin credentials are supplied. Firebase browser configuration contains only public client fields; Firebase ID tokens are verified by Admin SDK on the server. Session QR secrets are random, expiring, and stored as hashes. Phone and kiosk join session-specific Socket.IO rooms.

Development defaults to `DEMO_MODE=true`, `CAMERA_ENABLED=false`, local SQLite and an explicit kiosk-only simulate-detection control. Production must set `DEMO_MODE=false`, Firebase client config, Firebase Admin service-account/ADC, `BASE_URL` (reachable from the user's phone), machine key and camera/model settings. The app uses the supplied `models/best.pt`; its checkpoint labels are `bottle` and `plastic-bottles`. Only the latter is eligible by default, but the model label alone cannot prove PET polymer composition. No camera or Firestore credential is present, so neither is claimed verified.

## Structure
- `app.py`: routes, HTTP auth, Socket.IO orchestration and session expiry.
- `ecobeach/store.py`: SQLite/Firestore persistence and idempotent balance transaction.
- `ecobeach/camera.py`: guarded camera lifecycle, YOLO tracking and MJPEG preview.
- `templates/`, `static/`: phone and machine interfaces.
- `tests/`: API/session tests in isolated temporary SQLite.
