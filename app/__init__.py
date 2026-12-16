"""DocChat application package.

Load `.env` here, before any submodule reads an environment variable —
otherwise import order decides whether a module sees the file at all.
"""
from dotenv import load_dotenv

load_dotenv()
