import os

from .base import *  # noqa: F401,F403

DEBUG = True

ALLOWED_HOSTS = os.environ.get('ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')

# Manifest do whitenoise só existe depois do `collectstatic` (feito no build
# de produção). Em dev/testes (DEBUG=False no test runner) usa o storage
# simples, senão qualquer página do painel quebra nos testes.
STORAGES = {
    **STORAGES,  # noqa: F405
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}
