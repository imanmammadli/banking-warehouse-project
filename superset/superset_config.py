import os

SECRET_KEY = os.environ["SUPERSET_SECRET_KEY"]
SQLALCHEMY_DATABASE_URI = os.environ["SUPERSET_DB_URI"]
WTF_CSRF_ENABLED = True
# Yalnız localhost-da HTTP ilə işləyir
TALISMAN_ENABLED = False
# Airflow da localhost-dadır və "session" cookie-sindən istifadə edir.
# Brauzer cookie-ləri porta görə ayırmır, eyni ad bir-birinin girişini pozur.
SESSION_COOKIE_NAME = "superset_session"
