import os
from flask import Flask
from config import Config
from app.extensions import db, login_manager
from app.models import User


def create_app(config_class=Config, test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)
    if test_config:
        app.config.update(test_config)

    os.makedirs(app.instance_path, exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    from app.routes import auth_bp, pages_bp, api_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(pages_bp)
    app.register_blueprint(api_bp)

    with app.app_context():
        if not app.config.get("SKIP_INITIAL_SEED"):
            from app.services.seed import ensure_initialized
            ensure_initialized()
        else:
            db.create_all()

    return app
