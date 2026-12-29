import os
import requests
from dotenv import load_dotenv
from urllib.parse import urljoin

load_dotenv(override=True)

BASE_URL = os.getenv("BASE_URL")
USER_NAME = os.getenv("USER_NAME")
PASSWORD = os.getenv("PASSWORD")

def login(username=None, password=None):
    """
    Log in and return a session containing cookies.
    """

    username = USER_NAME if username is None else username
    password = PASSWORD if password is None else password
    if not all([BASE_URL, username, password]):
        raise ValueError("Missing SFIS URL or credentials")

    session = requests.Session()
    login_url = urljoin(
        BASE_URL,
        "/SFIS/Member/resources/func_login.jsp"
    )

    params = {
        "User_Name": username,
        "Pass_Word": password,
        "Func_Name": "LOGIN"
    }

    try:
        response = session.get(login_url, params=params, timeout=15)
        response.raise_for_status()
        result = response.json()
        message = str(result.get("RES", ""))
        if "Account does not exist" in message or "密碼錯誤" in message or "mmErrorMsg13" in message:
            raise RuntimeError("Login failed")

        # This is the existing application's login check, not proof of authentication.
        if not session.cookies.get("JSESSIONID"):
            raise RuntimeError("JSESSIONID not found")
    except Exception:
        session.close()
        raise

    return session
