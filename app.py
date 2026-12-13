from __future__ import annotations
import hashlib, os, secrets, threading, time
from datetime import datetime, timezone
from pathlib import Path
from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request, Response
from flask_socketio import SocketIO, join_room, emit
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from ecobeach.store import SQLiteStore, FirestoreStore
from ecobeach.camera import CameraManager

ROOT=Path(__file__).resolve().parent
load_dotenv(ROOT/'.env')
DEMO=os.getenv('DEMO_MODE','true').lower()=='true'
MACHINE=os.getenv('MACHINE_ID','EB-012')
MACHINE_KEY=os.getenv('MACHINE_API_KEY','dev-only-machine-key')
POINTS=int(os.getenv('POINTS_PER_BOTTLE','5'))
TTL=max(30,int(os.getenv('QR_SESSION_TTL_SECONDS','180')))
SOCKET=SocketIO(async_mode='threading',cors_allowed_origins=[])
APP=None; STORE=None; CAMERA=None; socket_users={}; socket_machines={}; lock=threading.RLock()

def token_hash(s): return hashlib.sha256(s.encode()).hexdigest()
def emit_session(event,data,session):
    SOCKET.emit(event,data,room='session:'+session['session_id'] if 'session_id' in session else 'session:'+session['sessionId'])
    mid=session.get('machine_id') or session.get('machineId')
    if mid: SOCKET.emit(event,data,room='machine:'+mid)

def auth_user():
    raw=request.headers.get('Authorization','').removeprefix('Bearer ').strip()
    if not raw:return None
    if raw.startswith('demo.') and DEMO:
        try:return URLSafeTimedSerializer(APP.config['SECRET_KEY'],salt='ecobeach-demo').loads(raw[5:],max_age=86400)
        except (BadSignature,SignatureExpired):return None
    try:
        from firebase_admin import auth as fb_auth
        claims=fb_auth.verify_id_token(raw)
        return {'uid':claims['uid'],'name':claims.get('name') or claims.get('email','EcoBeach'),'email':claims.get('email','')}
    except Exception:return None

def machine_auth():
    key=request.headers.get('X-Machine-Key') or request.args.get('machineKey') or (request.json or {}).get('machineKey','')
    return secrets.compare_digest(str(key),MACHINE_KEY)

def create_app():
    global APP,STORE,CAMERA
    app=Flask(__name__,template_folder=str(ROOT/'templates'),static_folder=str(ROOT/'static'))
    app.config['SECRET_KEY']=os.getenv('SECRET_KEY','local-demo-secret-change-me')
    APP=app
    dbpath=os.getenv('DATA_DIR',str(ROOT/'.data'))
    if os.path.isdir(dbpath) or not dbpath.endswith(('.db','.sqlite','.sqlite3')): dbpath=str(Path(dbpath)/'ecobeach.sqlite3')
    if not DEMO and os.getenv('FIREBASE_SERVICE_ACCOUNT_PATH'):
        import firebase_admin
        from firebase_admin import credentials, firestore
        if not firebase_admin._apps:
            firebase_admin.initialize_app(credentials.Certificate(os.environ['FIREBASE_SERVICE_ACCOUNT_PATH']))
        STORE=FirestoreStore(firestore.client())
    else: STORE=SQLiteStore(dbpath)
    cfg={'CAMERA_ENABLED':os.getenv('CAMERA_ENABLED','false').lower()=='true','CAMERA_INDEX':int(os.getenv('CAMERA_INDEX','0')),'YOLO_MODEL_PATH':os.getenv('YOLO_MODEL_PATH',str(ROOT/'models/best.pt')),'YOLO_CONFIDENCE':float(os.getenv('YOLO_CONFIDENCE','.45')),'YOLO_ACCEPTED_CLASS_NAMES':os.getenv('YOLO_ACCEPTED_CLASS_NAMES','plastic-bottles')}
    def camera_emit(event,data):
        if CAMERA and CAMERA.session_id:
            s=STORE.session(CAMERA.session_id)
            if s: emit_session(event,data,s)
    def camera_count(sid,label,confidence,track_id):
        s=STORE.session(sid)
        if not s or s.get('status')!='active':return
        count=int(s.get('bottles_count',s.get('bottlesCount',0)))+1
        updated=STORE.set_count(sid,count,count*POINTS)
        payload={'sessionId':sid,'bottlesCount':count,'pointsEarned':count*POINTS,'label':label,'confidence':round(confidence,3),'trackId':track_id}
        emit_session('bottle_detected',payload,updated);emit_session('count_updated',payload,updated)
    CAMERA=CameraManager(camera_emit,camera_count,cfg)
    @app.get('/')
    def phone():return render_template('index.html')
    @app.get('/machine')
    def machine():return render_template('machine.html',machine_id=MACHINE)
    @app.get('/api/bootstrap')
    def bootstrap():
        names=['FIREBASE_API_KEY','FIREBASE_AUTH_DOMAIN','FIREBASE_PROJECT_ID','FIREBASE_APP_ID','FIREBASE_MESSAGING_SENDER_ID','FIREBASE_STORAGE_BUCKET']
        return jsonify(demoMode=DEMO,pointsPerBottle=POINTS,firebase={k.removeprefix('FIREBASE_').lower():os.getenv(k,'') for k in names},firebaseReady=all(os.getenv(k) for k in ['FIREBASE_API_KEY','FIREBASE_PROJECT_ID','FIREBASE_APP_ID']))
    @app.post('/api/demo/login')
    def demo_login():
        if not DEMO:return jsonify(error='Demo login disabled'),403
        body=request.get_json(force=True);email=(body.get('email') or 'visitor@ecobeach.test').strip().lower();name=(body.get('name') or email.split('@')[0] or 'Visiteur').strip()[:80]
        uid='demo:'+hashlib.sha256(email.encode()).hexdigest()[:24]; user=STORE.ensure_user(uid,name,email)
        signed=URLSafeTimedSerializer(app.config['SECRET_KEY'],salt='ecobeach-demo').dumps({'uid':uid,'name':name,'email':email})
        return jsonify(token='demo.'+signed,user=user)
    @app.get('/api/profile')
    def profile():
        u=auth_user()
        if not u:return jsonify(error='Authentication required'),401
        user=STORE.ensure_user(u['uid'],u.get('name','EcoBeach'),u.get('email',''))
        return jsonify(user=user,history=STORE.history(u['uid']))
    @app.post('/api/sessions')
    def new_session():
        if not machine_auth():return jsonify(error='Machine authorization required'),403
        sid=secrets.token_urlsafe(18); raw=secrets.token_urlsafe(32); exp=time.time()+TTL
        STORE.create_session(sid,token_hash(raw),exp,MACHINE)
        return jsonify(sessionId=sid,token=raw,expiresAt=exp,machineId=MACHINE,status='waiting',ttl=TTL)
    @app.post('/api/sessions/join')
    def join_session():
        u=auth_user()
        if not u:return jsonify(error='Sign in before joining'),401
        b=request.get_json(force=True);sid=str(b.get('sessionId',''));raw=str(b.get('token',''))
        s=STORE.join(sid,token_hash(raw),u['uid'],u.get('name','EcoBeach'),u.get('email',''))
        if not s:return jsonify(error='QR expired, invalid, or already used'),409
        SOCKET.emit('user_joined',{'sessionId':sid,'username':u.get('name'),'status':'active'},room='machine:'+MACHINE)
        CAMERA.start(sid)
        emit_session('recycling_started',{'sessionId':sid,'status':'active','username':u.get('name')},s)
        return jsonify(session=s)
    @app.get('/api/sessions/<sid>')
    def get_session(sid):
        u=auth_user();s=STORE.session(sid)
        if not s:return jsonify(error='Session not found'),404
        if not u or u['uid']!=s.get('user_id',s.get('userId')):return jsonify(error='Forbidden'),403
        return jsonify(session=s)
    @app.post('/api/demo/detection')
    def demo_detection():
        if not DEMO or not machine_auth():return jsonify(error='Development machine action unavailable'),403
        b=request.get_json(force=True);sid=b.get('sessionId');s=STORE.session(sid)
        if not s or s.get('status')!='active':return jsonify(error='No active user session'),409
        count=int(s.get('bottles_count',s.get('bottlesCount',0)))+1
        s=STORE.set_count(sid,count,count*POINTS);data={'sessionId':sid,'bottlesCount':count,'pointsEarned':count*POINTS,'label':'plastic-bottles (simulated)'}
        emit_session('bottle_detected',data,s);emit_session('count_updated',data,s);return jsonify(data)
    @app.post('/api/sessions/<sid>/finish')
    def finish(sid):
        if not machine_auth():return jsonify(error='Machine authorization required'),403
        CAMERA.stop();s=STORE.finish(sid,POINTS)
        if not s:return jsonify(error='Session is not active'),409
        emit_session('session_finished',s,s);return jsonify(session=s)
    @app.get('/api/camera/stream')
    def camera_stream():
        if not CAMERA.session_id or not CAMERA.jpeg:return jsonify(error='Camera stream unavailable'),503
        return Response(CAMERA.stream(),mimetype='multipart/x-mixed-replace; boundary=frame')
    @SOCKET.on('connect')
    def socket_connect(auth):
        auth=auth or {};mid=auth.get('machineId')
        if mid and secrets.compare_digest(str(auth.get('machineKey','')),MACHINE_KEY):
            socket_machines[request.sid]=mid;join_room('machine:'+mid);emit('machine_registered',{'machineId':mid,'status':'connected'});return
        token=auth.get('token','')
        with app.test_request_context('/',headers={'Authorization':'Bearer '+token}):u=auth_user()
        if not u:return False
        socket_users[request.sid]=u['uid'];join_room('user:'+u['uid'])
    @SOCKET.on('subscribe_session')
    def subscribe(data):
        uid=socket_users.get(request.sid);sid=(data or {}).get('sessionId');s=STORE.session(sid) if sid else None
        if uid and s and uid==s.get('user_id',s.get('userId')):join_room('session:'+sid)
        elif request.sid in socket_machines and s and s.get('machine_id',s.get('machineId'))==socket_machines[request.sid]:join_room('session:'+sid)
    @SOCKET.on('disconnect')
    def disconnect():socket_users.pop(request.sid,None);socket_machines.pop(request.sid,None)
    return app

app=create_app()
if __name__=='__main__':SOCKET.run(app,host='0.0.0.0',port=int(os.getenv('PORT','3000')),allow_unsafe_werkzeug=True)
