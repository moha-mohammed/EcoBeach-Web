import os, tempfile, time
import pytest
os.environ['DEMO_MODE']='true'
os.environ['DATA_DIR']=tempfile.mkdtemp()
os.environ['MACHINE_API_KEY']='test-key'
from app import create_app, SOCKET

@pytest.fixture
def client():
    app=create_app();app.config['TESTING']=True
    return app.test_client()

def test_qr_join_count_finish_is_idempotent(client):
    machine={'X-Machine-Key':'test-key','Content-Type':'application/json'}
    qr=client.post('/api/sessions',headers=machine,json={}).get_json()
    login=client.post('/api/demo/login',json={'email':'a@example.test','name':'A'}).get_json()
    user={'Authorization':'Bearer '+login['token'],'Content-Type':'application/json'}
    joined=client.post('/api/sessions/join',headers=user,json={'sessionId':qr['sessionId'],'token':qr['token']})
    assert joined.status_code==200
    assert joined.get_json()['session']['status']=='active'
    # Only the authenticated kiosk-side demo endpoint can increment a bottle.
    assert client.post('/api/demo/detection',headers=machine,json={'sessionId':qr['sessionId']}).status_code==200
    assert client.post('/api/demo/detection',headers=user,json={'sessionId':qr['sessionId']}).status_code==403
    first=client.post('/api/sessions/'+qr['sessionId']+'/finish',headers=machine,json={}).get_json()['session']
    second=client.post('/api/sessions/'+qr['sessionId']+'/finish',headers=machine,json={}).get_json()['session']
    assert first['points_earned']==5 and second['points_earned']==5
    profile=client.get('/api/profile',headers=user).get_json()['user']
    assert profile['total_points']==5 and profile['total_bottles']==1

def test_invalid_qr_cannot_join(client):
    qr=client.post('/api/sessions',headers={'X-Machine-Key':'test-key'},json={}).get_json()
    u=client.post('/api/demo/login',json={'email':'b@example.test'}).get_json()['token']
    r=client.post('/api/sessions/join',headers={'Authorization':'Bearer '+u},json={'sessionId':qr['sessionId'],'token':'wrong'})
    assert r.status_code==409
