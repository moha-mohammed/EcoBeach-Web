from __future__ import annotations
import os, sqlite3, threading, uuid
from datetime import datetime, timezone

def now(): return datetime.now(timezone.utc).isoformat()

class SQLiteStore:
    def __init__(self, path):
        self.path=path; os.makedirs(os.path.dirname(path) or '.',exist_ok=True); self.lock=threading.RLock()
        with self.db() as c:
            c.executescript('''CREATE TABLE IF NOT EXISTS users(uid TEXT PRIMARY KEY,username TEXT,email TEXT,total_points INTEGER DEFAULT 0,total_bottles INTEGER DEFAULT 0,created_at TEXT);
            CREATE TABLE IF NOT EXISTS sessions(session_id TEXT PRIMARY KEY,token_hash TEXT,expires_at REAL,machine_id TEXT,user_id TEXT,username TEXT,status TEXT,bottles_count INTEGER DEFAULT 0,points_earned INTEGER DEFAULT 0,started_at TEXT,finished_at TEXT,created_at TEXT);
            CREATE TABLE IF NOT EXISTS transactions(session_id TEXT PRIMARY KEY,user_id TEXT,points INTEGER,bottles_count INTEGER,created_at TEXT);
            CREATE TABLE IF NOT EXISTS machines(machine_id TEXT PRIMARY KEY,status TEXT,current_session_id TEXT,last_seen TEXT);''')
    def db(self):
        c=sqlite3.connect(self.path,timeout=15); c.row_factory=sqlite3.Row; c.execute('PRAGMA journal_mode=WAL'); return c
    def ensure_user(self,uid,name,email):
        with self.lock,self.db() as c:
            c.execute('INSERT OR IGNORE INTO users VALUES(?,?,?,0,0,?)',(uid,name,email,now()))
            c.execute('UPDATE users SET username=?,email=? WHERE uid=?',(name,email,uid))
        return self.user(uid)
    def user(self,uid):
        with self.db() as c:
            r=c.execute('SELECT * FROM users WHERE uid=?',(uid,)).fetchone()
            return dict(r) if r else None
    def history(self,uid):
        with self.db() as c:return [dict(r) for r in c.execute('SELECT * FROM sessions WHERE user_id=? AND status="finished" ORDER BY finished_at DESC LIMIT 50',(uid,))]
    def create_session(self,sid,token_hash,expiry,machine):
        t=now()
        with self.lock,self.db() as c:
            c.execute('INSERT INTO sessions(session_id,token_hash,expires_at,machine_id,status,created_at) VALUES(?,?,?,?,?,?)',(sid,token_hash,expiry,machine,'waiting',t))
            c.execute('INSERT OR REPLACE INTO machines VALUES(?,?,?,?)',(machine,'waiting',sid,t))
        return self.session(sid)
    def session(self,sid):
        with self.db() as c:
            r=c.execute('SELECT * FROM sessions WHERE session_id=?',(sid,)).fetchone();return dict(r) if r else None
    def join(self,sid,token_hash,uid,name,email):
        with self.lock,self.db() as c:
            row=c.execute('SELECT * FROM sessions WHERE session_id=?',(sid,)).fetchone()
            if not row or row['status']!='waiting' or row['expires_at']<__import__('time').time() or row['token_hash']!=token_hash:return None
            c.execute('INSERT OR IGNORE INTO users VALUES(?,?,?,0,0,?)',(uid,name,email,now()))
            c.execute('UPDATE users SET username=?,email=? WHERE uid=?',(name,email,uid))
            c.execute('UPDATE sessions SET user_id=?,username=?,status="active",started_at=? WHERE session_id=?',(uid,name,now(),sid))
            c.execute('UPDATE machines SET status="active",last_seen=? WHERE machine_id=?',(now(),row['machine_id']))
        return self.session(sid)
    def set_count(self,sid,count,points):
        with self.lock,self.db() as c:
            c.execute('UPDATE sessions SET bottles_count=?,points_earned=? WHERE session_id=? AND status="active"',(count,points,sid))
        return self.session(sid)
    def finish(self,sid,points_per):
        with self.lock,self.db() as c:
            c.execute('BEGIN IMMEDIATE'); r=c.execute('SELECT * FROM sessions WHERE session_id=?',(sid,)).fetchone()
            if not r: c.rollback(); return None
            if r['status']=='finished': c.commit(); return dict(r)
            if r['status']!='active': c.rollback(); return None
            pts=r['bottles_count']*points_per; stamp=now()
            c.execute('UPDATE sessions SET status="finished",points_earned=?,finished_at=? WHERE session_id=?',(pts,stamp,sid))
            c.execute('INSERT OR IGNORE INTO transactions VALUES(?,?,?,?,?)',(sid,r['user_id'],pts,r['bottles_count'],stamp))
            if c.execute('SELECT changes()').fetchone()[0]: c.execute('UPDATE users SET total_points=total_points+?,total_bottles=total_bottles+? WHERE uid=?',(pts,r['bottles_count'],r['user_id']))
            c.execute('UPDATE machines SET status="waiting",current_session_id=NULL,last_seen=? WHERE machine_id=?',(stamp,r['machine_id']))
            c.commit()
        return self.session(sid)
    def expire(self,sid):
        with self.lock,self.db() as c:
            c.execute('UPDATE sessions SET status="expired" WHERE session_id=? AND status="waiting"',(sid,))
            c.execute('UPDATE machines SET status="waiting",current_session_id=NULL,last_seen=? WHERE current_session_id=?',(now(),sid))

class FirestoreStore:
    def __init__(self, client): self.db=client; self.lock=threading.RLock()
    def ensure_user(self,uid,name,email):
        ref=self.db.collection('users').document(uid); snap=ref.get(); data=snap.to_dict() or {}
        data.update({'uid':uid,'username':name,'email':email,'totalPoints':int(data.get('totalPoints',0)),'totalBottles':int(data.get('totalBottles',0)),'createdAt':data.get('createdAt',now())}); ref.set(data,merge=True); return data
    def user(self,uid):
        s=self.db.collection('users').document(uid).get();return s.to_dict() if s.exists else None
    def history(self,uid):return [s.to_dict() for s in self.db.collection('sessions').where('userId','==',uid).where('status','==','finished').stream()]
    def create_session(self,sid,token_hash,expiry,machine):
        d={'sessionId':sid,'tokenHash':token_hash,'expiresAt':expiry,'machineId':machine,'status':'waiting','bottlesCount':0,'pointsEarned':0,'createdAt':now()};self.db.collection('sessions').document(sid).set(d);return d
    def session(self,sid):
        s=self.db.collection('sessions').document(sid).get();return s.to_dict() if s.exists else None
    def join(self,sid,token_hash,uid,name,email):
        ref=self.db.collection('sessions').document(sid); txn=self.db.transaction()
        @__import__('firebase_admin').firestore.transactional
        def op(tx):
            s=tx.get(ref)
            if not s.exists:return None
            d=s.to_dict()
            if d.get('status')!='waiting' or d.get('expiresAt',0)<__import__('time').time() or d.get('tokenHash')!=token_hash:return None
            tx.update(ref,{'userId':uid,'username':name,'status':'active','startedAt':now()})
            tx.set(self.db.collection('users').document(uid),{'uid':uid,'username':name,'email':email,'totalPoints':0,'totalBottles':0,'createdAt':now()},merge=True)
            return {**d,'userId':uid,'username':name,'status':'active','startedAt':now()}
        return op(txn)
    def set_count(self,sid,count,points):
        self.db.collection('sessions').document(sid).update({'bottlesCount':count,'pointsEarned':points});return self.session(sid)
    def finish(self,sid,points_per):
        from firebase_admin import firestore
        sr=self.db.collection('sessions').document(sid); txn=self.db.transaction()
        @firestore.transactional
        def op(tx):
            s=tx.get(sr)
            if not s.exists:return None
            d=s.to_dict()
            if d.get('status')=='finished':return d
            if d.get('status')!='active':return None
            ur=self.db.collection('users').document(d['userId']); tr=self.db.collection('transactions').document(sid)
            u=tx.get(ur); prev=u.to_dict() or {}; pts=int(d.get('bottlesCount',0))*points_per
            result={**d,'status':'finished','pointsEarned':pts,'finishedAt':now()}
            tx.update(sr,{'status':'finished','pointsEarned':pts,'finishedAt':result['finishedAt']})
            tx.set(ur,{**prev,'totalPoints':int(prev.get('totalPoints',0))+pts,'totalBottles':int(prev.get('totalBottles',0))+int(d.get('bottlesCount',0))},merge=True)
            tx.create(tr,{'transactionId':sid,'userId':d['userId'],'sessionId':sid,'points':pts,'bottlesCount':d.get('bottlesCount',0),'createdAt':result['finishedAt']})
            return result
        try:return op(txn)
        except Exception:
            d=self.session(sid)
            if d and d.get('status')=='finished':return d
            raise
    def expire(self,sid):
        ref=self.db.collection('sessions').document(sid);d=self.session(sid)
        if d and d.get('status')=='waiting':ref.update({'status':'expired'})
