# extensions.py
from flask_sqlalchemy import SQLAlchemy
from flask_mail import Mail
from flask_caching import Cache
from flask_migrate import Migrate
from flask_socketio import SocketIO
from flask_wtf.csrf import CSRFProtect

db = SQLAlchemy()
mail = Mail()
cache = Cache()
migrate = Migrate()
socketio = SocketIO()
csrf = CSRFProtect()