import os
from app import app, SOCKET
if __name__ == '__main__':
    SOCKET.run(app, host='0.0.0.0', port=int(os.getenv('PORT', '3000')), allow_unsafe_werkzeug=True)
