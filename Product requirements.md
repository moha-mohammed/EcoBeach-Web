# Product requirements

- Preserve the supplied French EcoBeach DZ mobile interface, its blue/green palette, rewards, history, map and profile screens.
- Provide `/machine` as a separate kiosk interface and `/` as the phone interface; synchronize session state through Flask-SocketIO.
- A short-lived, high-entropy QR session can be joined by an authenticated user. Camera activation starts only after a valid join.
- Only the configured `plastic-bottles` class from the supplied custom YOLO model is eligible for one-time counting per tracker ID. This label is not independently verified as PET resin.
- Points are computed and credited on the server, exactly once per finished session. The phone cannot change bottle counts or balances.
- Demo mode is visibly labelled and is the default without credentials/hardware. It uses local SQLite and machine-side simulated detections; it is not production authentication or physical detection.
- Firebase Auth/Firestore and OpenCV/YOLO are optional runtime integrations requiring configuration. No private credentials belong in browser code.
- Never claim Firebase, camera, or model inference was tested unless that integration actually ran successfully.
