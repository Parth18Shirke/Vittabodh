"""Tests must never reach the real Firebase project, even on a PC whose .env holds the key."""
import os

os.environ["FIREBASE_SERVICE_ACCOUNT_PATH"] = ""  # set before app.py reads .env, which keeps values that already exist
