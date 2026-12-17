"""Shared API test helpers."""
import os
import requests

def get_base_url(default: str = 'http://localhost:8000') -> str:
    return os.getenv('API_BASE_URL', default).rstrip('/')
