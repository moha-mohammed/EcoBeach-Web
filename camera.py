from __future__ import annotations
import os, threading, time

class CameraManager:
    def __init__(self, emit, update_count, config):
        self.emit, self.update_count, self.config = emit, update_count, config
        self.lock = threading.RLock(); self.thread = None; self.stop_event = threading.Event()
        self.session_id = None; self.camera = None; self.jpeg = None; self.counted = set()

    def start(self, session_id):
        if not self.config['CAMERA_ENABLED']:
            self.emit('camera_status', {'status':'demo_unavailable','message':'Caméra désactivée — mode démo'})
            return False
        with self.lock:
            if self.thread and self.thread.is_alive():
                if self.session_id == session_id: return True
                self.stop()
            self.session_id = session_id; self.counted = set(); self.stop_event = threading.Event()
            self.thread = threading.Thread(target=self._run, args=(session_id,), daemon=True)
            self.thread.start(); return True

    def stop(self):
        self.stop_event.set()
        if self.camera is not None:
            try: self.camera.release()
            except Exception: pass
        self.camera = None

    def stream(self):
        while not self.stop_event.is_set():
            frame = self.jpeg
            if frame:
                yield b'--frame\r\nContent-Type: image/jpeg\r\n\r\n'+frame+b'\r\n'
            time.sleep(.08)

    def _run(self, session_id):
        try:
            import cv2
            from ultralytics import YOLO
            model_path=self.config['YOLO_MODEL_PATH']
            if not os.path.isfile(model_path): raise FileNotFoundError('YOLO model missing: '+model_path)
            model=YOLO(model_path)
            names=model.names
            accepted={n.strip().casefold() for n in self.config['YOLO_ACCEPTED_CLASS_NAMES'].split(',') if n.strip()}
            ids={int(i) for i,n in names.items() if str(n).casefold() in accepted}
            if not ids: raise RuntimeError(f'No configured classes {sorted(accepted)} in model labels {names}')
            self.camera=cv2.VideoCapture(self.config['CAMERA_INDEX'])
            if not self.camera.isOpened(): raise RuntimeError('OpenCV could not open the configured camera')
            self.emit('camera_status', {'status':'running','message':'Modèle chargé: '+', '.join(str(names[i]) for i in ids)})
            while not self.stop_event.is_set():
                ok, frame=self.camera.read()
                if not ok: raise RuntimeError('Camera frame read failed')
                result=model.track(frame, persist=True, conf=self.config['YOLO_CONFIDENCE'], tracker='bytetrack.yaml', verbose=False)[0]
                if result.boxes is not None:
                    boxes=result.boxes
                    coords=boxes.xyxy.cpu().tolist(); clses=boxes.cls.cpu().tolist(); confs=boxes.conf.cpu().tolist()
                    tids=boxes.id.int().cpu().tolist() if boxes.id is not None else [None]*len(coords)
                    for xy, cls, conf, tid in zip(coords, clses, confs, tids):
                        name=str(names[int(cls)])
                        x1,y1,x2,y2=map(int,xy)
                        color=(32,200,113) if int(cls) in ids else (0,170,220)
                        cv2.rectangle(frame,(x1,y1),(x2,y2),color,2)
                        cv2.putText(frame,f'{name} {conf:.2f}',(x1,max(20,y1-8)),cv2.FONT_HERSHEY_SIMPLEX,.55,color,2)
                        if int(cls) in ids and tid is not None and tid not in self.counted:
                            self.counted.add(tid); self.update_count(session_id, name, float(conf), int(tid))
                ok, encoded=cv2.imencode('.jpg',frame,[int(cv2.IMWRITE_JPEG_QUALITY),78])
                if ok: self.jpeg=encoded.tobytes()
        except Exception as exc:
            self.emit('camera_error', {'message':str(exc)})
            self.emit('camera_status', {'status':'error','message':str(exc)})
        finally:
            if self.camera is not None:
                try:self.camera.release()
                except Exception:pass
            self.camera=None; self.jpeg=None
