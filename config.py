import os
from datetime import timedelta

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'your-secret-key-change-in-production'
    
    # Session configuration
    PERMANENT_SESSION_LIFETIME = timedelta(hours=24)
    
    # Admin verification code
    ADMIN_VERIFICATION_CODE = 'admin2024'
    
    # File paths
    EXPERIMENTS_DIR = 'experiments'

    # Debug-only participant metadata shown on the question page.
    # Set to False in production to hide subject/category/audio identifiers.
    SHOW_EXPERIMENT_DEBUG_METADATA = False
    
    # Upload configuration
    MAX_CONTENT_LENGTH = 100 * 1024 * 1024  # 100MB max file size
