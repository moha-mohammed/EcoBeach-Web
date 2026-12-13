# EcoBeach DZ prototype

This project keeps the supplied French EcoBeach mobile UI and adds a synchronized machine kiosk. It is a prototype, not a verified production recycling service. By default it starts in **DEMO MODE** with local SQLite, no physical camera, and no Firebase credentials. The gold “simulate bottle” action exists only on the machine page; phone clients cannot set their own bottle count or points.

## Start locally

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
cp .env.example .env
python run.py
```

Open `/` on a phone-sized screen for the mobile app and `/machine` on the kiosk computer. For a phone to scan the kiosk QR, open `/machine` using an HTTPS deployment/preview URL or the machine's LAN address (not `localhost`), and set `BASE_URL` to that same reachable origin for any server-generated links. The browser uses its current origin to construct the QR, so it never inserts localhost into the QR. Demo profiles are local per-email identities, not real accounts; session/database state is in `.data/ecobeach.sqlite3`.

## Firebase setup (optional real accounts and Firestore)

1. In the Firebase Console, create/select a project. Enable **Authentication → Sign-in method → Email/Password**. Create a **Firestore Database** in production mode.
2. Copy the Firebase Web App configuration into `.env` as `FIREBASE_API_KEY`, `FIREBASE_AUTH_DOMAIN`, `FIREBASE_PROJECT_ID`, `FIREBASE_APP_ID`, `FIREBASE_MESSAGING_SENDER_ID`, and `FIREBASE_STORAGE_BUCKET`. These are browser client settings, not a service-account private key.
3. In **Project settings → Service accounts**, create a private service-account JSON for the backend. Store it outside the repository, then set `FIREBASE_SERVICE_ACCOUNT_PATH=/secure/path/service-account.json`. Never commit this file, paste it into the browser, or expose it to users. On managed hosting, supply the credential through an approved secret/identity mechanism rather than committing a JSON file.
4. Set `DEMO_MODE=false`, `SECRET_KEY` to a long random value, and set a separate random `MACHINE_API_KEY`. On first kiosk use outside demo mode, enter that key in the kiosk prompt; it is held only in the kiosk tab session. Install `firestore.rules` in the Firebase Rules editor. Client writes are denied; Flask's Admin SDK performs session/balance writes and verifies Firebase ID tokens.
5. Restart the app. Register/login uses Firebase Auth. The browser sends its Firebase ID token to Flask; Flask verifies it with Admin SDK. Firestore stores users, sessions, and one transaction per finished session. Point awards run in a Firestore transaction and cannot be requested as arbitrary client balance changes.

If Firebase is not configured, stay in demo mode. Firebase setup has not been tested against your project because no Firebase project credentials were supplied.

## Camera and uploaded YOLO model

The uploaded `best.pt` is installed at `models/best.pt`. Its checkpoint metadata contains two labels: `bottle` and `plastic-bottles`; this prototype accepts only `plastic-bottles` by default. A class name is not scientific evidence that the detected resin is PET. Confirm the training dataset/validation and camera placement before using this for real rewards. The UI explicitly describes that limitation.

To try actual inference on a machine with a USB camera, set `CAMERA_ENABLED=true`, `CAMERA_INDEX=0` (adjust for your device), `YOLO_MODEL_PATH=models/best.pt`, `YOLO_CONFIDENCE=0.45`, and `YOLO_ACCEPTED_CLASS_NAMES=plastic-bottles`, then restart. Camera starts after a valid user join and is released on finish/error. Tracking IDs are counted once per session. The runtime requires OpenCV-compatible camera access and an Ultralytics/PyTorch-compatible environment; neither the physical camera nor model inference was available for verification in this build.

## Configuration reference

`MACHINE_ID` identifies the kiosk; `MACHINE_API_KEY` authorizes kiosk actions; `QR_SESSION_TTL_SECONDS` sets QR expiry; `POINTS_PER_BOTTLE` controls server-side awards; `BASE_URL` should be reachable by the phone; and `DATA_DIR` selects the local demo database. Never use the demo machine key or demo sign-in in production.

## Tests and events

Run `pytest -q`. REST endpoints include `POST /api/sessions` (machine only), `POST /api/sessions/join` (authenticated user plus QR token), `POST /api/demo/detection` (demo/kiosk only), `POST /api/sessions/<id>/finish` (machine only), and `GET /api/profile`. Socket.IO events include `machine_registered`, `user_joined`, `recycling_started`, `bottle_detected`, `count_updated`, `camera_status`, `camera_error`, and `session_finished`; clients subscribe to session-specific rooms.

Do not set `DEMO_MODE=false` until Firebase Admin credentials, Firebase web settings, `SECRET_KEY`, and the kiosk key are in place. Firestore security rules are in `firestore.rules`.
