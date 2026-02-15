from pathlib import Path
from datetime import timedelta
import os
from dotenv import load_dotenv
import os
from dotenv import load_dotenv
from urllib.parse import urlparse, parse_qsl

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv()

SECRET_KEY = os.getenv('SECRET_KEY', 'your-secret-key-here')
DEBUG = os.getenv("DEBUG", "False").lower() == "true"
CORS_ALLOW_ALL_ORIGINS = os.getenv(
    "CORS_ALLOW_ALL_ORIGINS", "False"
).lower() == "true"
CORS_ALLOW_CREDENTIALS = True
ALLOWED_HOSTS = os.getenv('ALLOWED_HOSTS', '*').split(',')

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o")
OPENAI_TIMEOUT_SECONDS = int(os.getenv("OPENAI_TIMEOUT_SECONDS", "12"))


# Application definition

INSTALLED_APPS = [
    # third-party apps
        "corsheaders",
    # django services
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.postgres',
    # rest framework and swagger
    "rest_framework",
    "drf_spectacular",
    "rest_framework_simplejwt.token_blacklist",
    #apps
    "apps.users",
    "apps.units",
    "apps.core",
    "apps.projects",
    "apps.developers",
    "apps.systems",
    ]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_THROTTLE_CLASSES": (
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"] = {
    "anon": "60/min",
    "user": "600/min",
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(days=1),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=30),
    "AUTH_HEADER_TYPES": ("Bearer",),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
}

# Custom User Model
AUTH_USER_MODEL = 'users.User'

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# Database PostgreSQL
database_url = os.getenv("DATABASE_URL")
if not database_url:
    raise ValueError("DATABASE_URL environment variable is required for deployment")
tmpPostgres = urlparse(database_url)

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': tmpPostgres.path.replace('/', ''),
        'USER': tmpPostgres.username,
        'PASSWORD': tmpPostgres.password,
        'HOST': tmpPostgres.hostname,
        'PORT': tmpPostgres.port or 5432,
        'OPTIONS': dict(parse_qsl(tmpPostgres.query)),
    }
}
# Password validation

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]



LANGUAGE_CODE = 'en-us'

TIME_ZONE = 'UTC'

USE_I18N = True

USE_TZ = True


# Default primary key field type
# Avoid Django warning models.W042 by using BigAutoField.
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

STATIC_ROOT = os.path.join(BASE_DIR, "staticfiles")
STATIC_URL = 'static/'

# Media (served from DB storage)
MEDIA_URL = "/media/"

# Django 4.2+ storage configuration (Django 6 uses this).
STORAGES = {
    "default": {
        "BACKEND": "apps.core.storage.DatabaseStorage",
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}
# swagger settings
SPECTACULAR_SETTINGS = {
    "TITLE": "Real Estate Egypt Backend API",
    "DESCRIPTION": "API documentation for the Real Estate Egypt Backend sample and easy to use.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    # Make Swagger easier to scan.
    "SORT_OPERATIONS": True,
    "SORT_OPERATION_PARAMETERS": True,
    # Control tag order + descriptions.
    "TAGS": [
        {"name": "Auth - Website/App", "description": "Website/app authentication endpoints."},
        {"name": "Auth - Developer Portal", "description": "Developer portal authentication endpoints."},
        {"name": "Website/App - Core", "description": "Public core endpoints (countries, cities, sliders, ads, features, articles)."},
        {"name": "Website/App - Search", "description": "Global search endpoint for projects and units."},
        {"name": "Dashboard - Core", "description": "Dashboard core endpoints (list/retrieve/create/update/delete)."},
        {"name": "Website/App - Developers", "description": "Public developers endpoints."},
        {"name": "Dashboard - Developers", "description": "Dashboard developers write/delete endpoints."},
        {"name": "Website/App - Projects", "description": "Public projects list/detail for website and app."},
        {"name": "Developer Portal - Projects", "description": "Developer portal project management endpoints (returns only the developer's own projects)."},
        {"name": "Dashboard - Projects", "description": "Dashboard project moderation endpoints."},
        {"name": "Website/App - Units", "description": "Public units list/detail for website and app."},
        {"name": "Developer Portal - Units", "description": "Developer portal unit management endpoints (returns only the developer's own units)."},
        {"name": "Dashboard - Units", "description": "Dashboard unit moderation endpoints."},
        {"name": "Website/App - Unit Types", "description": "Public unit type list/detail for website and app."},
        {"name": "Dashboard - Unit Types", "description": "Dashboard unit type management endpoints."},
        {"name": "Website/App - Customer", "description": "Customer-facing endpoints for website/app."},
        {"name": "Dashboard - Customer", "description": "Dashboard customer inquiry management endpoints."},
        {"name": "Dashboard Users", "description": "Dashboard user management (manager/superuser only)."},
    ],
    "CONTACT": {
        "name": "bassanthossamxx",
    },
    "LICENSE": {
        "name": "All rights reserved @ bassanthossamxx",
    },
}
