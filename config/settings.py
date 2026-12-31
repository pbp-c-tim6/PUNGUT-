from pathlib import Path
import os  

from dotenv import load_dotenv
# Load environment variables from .env file
load_dotenv()

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/6.1/howto/deployment/checklist/

PRODUCTION = os.getenv('PRODUCTION', 'False').lower() == 'true'

# Repo ini public: key di bawah hanya untuk lokal. Di PWS wajib isi env SECRET_KEY.
SECRET_KEY = os.getenv('SECRET_KEY')
if not SECRET_KEY:
    if PRODUCTION:
        from django.core.exceptions import ImproperlyConfigured
        raise ImproperlyConfigured('Env SECRET_KEY wajib diisi saat PRODUCTION=true.')
    SECRET_KEY = 'django-insecure-$i6tlbka^8ro6f*o5)1_5!=m#*yobrs=817xnvw-p@=(3ogsq6'

# Debug hanya di lokal; di PWS (PRODUCTION=true) halaman error tidak membuka daftar URL dan kode.
DEBUG = not PRODUCTION

# 10.0.2.2 = alamat komputer host dilihat dari emulator Android (untuk tes Flutter lokal)
ALLOWED_HOSTS = ["localhost","127.0.0.1","10.0.2.2","muhammad-sabri51-pungut.pws.cs.ui.ac.id",]


CSRF_TRUSTED_ORIGINS = ["https://muhammad-sabri51-pungut.pws.cs.ui.ac.id"]

# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'rest_framework.authtoken',
    'corsheaders',
    'core',
    'apps.accounts',
    'apps.activity',
    'apps.events',
    'apps.gamification',
    'apps.maps',    
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

# Django REST Framework (API untuk aplikasi Flutter)
# Flutter login lewat POST /api/auth/token/ lalu mengirim header
# "Authorization: Token <token>" di setiap request.
# Session tetap aktif supaya API bisa dicoba langsung di browser (browsable API).
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.TokenAuthentication',
        'rest_framework.authentication.SessionAuthentication',
    ],
    # Guest boleh GET, selain itu wajib login. Override per view kalau perlu.
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticatedOrReadOnly',
    ],
}

# CORS dibuka untuk pengembangan lokal agar Flutter Web dapat mengakses API.
# Production hanya menerima origin yang ditentukan secara eksplisit di env.
CORS_ALLOW_ALL_ORIGINS = (
    not PRODUCTION
    and os.getenv('CORS_ALLOW_ALL_ORIGINS', 'true').lower() == 'true'
)
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv('CORS_ALLOWED_ORIGINS', '').split(',')
    if origin.strip()
]
CORS_URLS_REGEX = r'^/api/.*$'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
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


# Database
# https://docs.djangoproject.com/en/6.1/ref/settings/#databases

if PRODUCTION:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.getenv('SUPABASE_DB_NAME'), 
            'USER': os.getenv('SUPABASE_DB_USER'),
            'PASSWORD': os.getenv('SUPABASE_DB_PASSWORD'),
            'HOST': os.getenv('SUPABASE_DB_HOST'),
            'PORT': os.getenv('SUPABASE_DB_PORT'),
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }


# Password validation
# https://docs.djangoproject.com/en/6.1/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': (
            'django.contrib.auth.password_validation.'
            'UserAttributeSimilarityValidator'
        ),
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


# Internationalization
# https://docs.djangoproject.com/en/6.1/topics/i18n/

LANGUAGE_CODE = 'en-us'

TIME_ZONE = 'Asia/Jakarta'

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/6.1/howto/static-files/

STATIC_URL = '/static/'
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

SUPABASE_STORAGE_BUCKET = os.getenv('SUPABASE_STORAGE_BUCKET')
SUPABASE_PROJECT_REF = os.getenv('SUPABASE_PROJECT_REF')
SUPABASE_S3_ACCESS_KEY_ID = os.getenv('SUPABASE_S3_ACCESS_KEY_ID')
SUPABASE_S3_SECRET_ACCESS_KEY = os.getenv('SUPABASE_S3_SECRET_ACCESS_KEY')

if (
    PRODUCTION
    and SUPABASE_STORAGE_BUCKET
    and SUPABASE_PROJECT_REF
    and SUPABASE_S3_ACCESS_KEY_ID
    and SUPABASE_S3_SECRET_ACCESS_KEY
):
    STORAGES = {
        'default': {
            'BACKEND': 'storages.backends.s3.S3Storage',
            'OPTIONS': {
                'bucket_name': SUPABASE_STORAGE_BUCKET,
                'access_key': SUPABASE_S3_ACCESS_KEY_ID,
                'secret_key': SUPABASE_S3_SECRET_ACCESS_KEY,
                'endpoint_url': f'https://{SUPABASE_PROJECT_REF}.supabase.co/storage/v1/s3',
                'region_name': os.getenv('SUPABASE_S3_REGION', 'ap-southeast-1'),
                'custom_domain': f'{SUPABASE_PROJECT_REF}.supabase.co/storage/v1/object/public/{SUPABASE_STORAGE_BUCKET}',
                'file_overwrite': False,
                'querystring_auth': False,
            },
        },
        'staticfiles': {
            'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
        },
    }
STATICFILES_DIRS = [BASE_DIR / 'static']
# Harus beda folder dengan STATICFILES_DIRS, kalau sama Django menolak start (staticfiles.E002).
STATIC_ROOT = BASE_DIR / 'staticfiles'
# WhiteNoise menyajikan static langsung dari folder sumber, jadi tidak bergantung pada collectstatic di PWS.
WHITENOISE_USE_FINDERS = True
LOGIN_URL = 'apps.accounts:login'

# Tanpa DEBUG, Django tidak mencetak traceback error 500 ke konsol; ini supaya tetap muncul di log PWS.
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {'console': {'class': 'logging.StreamHandler'}},
    'loggers': {'django.request': {'handlers': ['console'], 'level': 'ERROR'}},
}

SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

# Email
# https://docs.djangoproject.com/en/6.1/topics/email/#topic-email-configuration

MAILERS = {
    'default': {
        'BACKEND': 'django.core.mail.backends.console.EmailBackend',
    },
}

#set default user model to custom user model
AUTH_USER_MODEL = 'accounts.User'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
