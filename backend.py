# auth/backend.py
from __future__ import annotations
import os, json, time, getpass, requests, threading, pickle, sys
from pathlib import Path
from urllib.parse import urljoin
from typing import Optional

from telegram.api import send_telegram_message, wait_for_user_confirmation

BRAIN_API_URL = os.environ.get("BRAIN_API_URL", "https://api.worldquantbrain.com")

# 세션 저장 경로
SESSION_DIR = os.path.join(os.path.expanduser("~"), ".brain_sessions")
SESSION_FILE = os.path.join(SESSION_DIR, "shared_session.pkl")

# Platform-specific imports
if sys.platform == 'win32':
    import msvcrt
else:
    import fcntl


class SingleSession(requests.Session):
    """
    Thread-safe singleton Session with relogin lock and file persistence.
    
    This class ensures:
    1. Only one instance exists per Python process (singleton)
    2. Session is persisted to disk and can be shared across processes
    3. Thread-safe operations with relogin lock
    4. Cross-platform compatibility (Windows, Linux, Mac)
    """
    _instance = None
    _lock = threading.Lock()
    _relogin_lock = threading.RLock()
    _initialized = False

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self, *args, **kwargs):
        if not self._initialized:
            super(SingleSession, self).__init__(*args, **kwargs)
            self._initialized = True

    @classmethod
    def get_relogin_lock(cls):
        """Get the relogin lock for synchronized session refresh."""
        return cls._relogin_lock

    @classmethod
    def reset_instance(cls):
        """Reset singleton instance (useful for testing or forced reload)."""
        with cls._lock:
            cls._instance = None
            cls._initialized = False


def _acquire_file_lock(file_handle, timeout: float = 5.0) -> bool:
    """
    Acquire an exclusive lock on a file with timeout (cross-platform).
    
    Args:
        file_handle: Open file object
        timeout: Maximum seconds to wait for lock
    
    Returns:
        True if lock acquired, False if timeout
    """
    start = time.time()
    
    if sys.platform == 'win32':
        # Windows: Use msvcrt.locking
        while time.time() - start < timeout:
            try:
                # Lock 1 byte at the beginning of file
                msvcrt.locking(file_handle.fileno(), msvcrt.LK_NBLCK, 1)
                return True
            except IOError:
                time.sleep(0.1)
        return False
    else:
        # Unix/Linux/Mac: Use fcntl.flock
        while time.time() - start < timeout:
            try:
                fcntl.flock(file_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return True
            except IOError:
                time.sleep(0.1)
        return False


def _release_file_lock(file_handle) -> None:
    """
    Release file lock (cross-platform).
    
    Args:
        file_handle: Open file object
    """
    try:
        if sys.platform == 'win32':
            # Windows: Unlock the byte we locked
            msvcrt.locking(file_handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            # Unix/Linux/Mac: Release flock
            fcntl.flock(file_handle.fileno(), fcntl.LOCK_UN)
    except Exception:
        pass  # Ignore unlock errors


def save_session_to_file(session: SingleSession) -> bool:
    """
    Save session to pickle file with file locking (cross-platform).
    
    Returns:
        True if successful, False otherwise
    """
    os.makedirs(SESSION_DIR, exist_ok=True)
    
    try:
        # Write to temporary file first (atomic operation)
        temp_file = SESSION_FILE + ".tmp"
        with open(temp_file, "wb") as f:
            if _acquire_file_lock(f, timeout=5.0):
                pickle.dump(session, f)
                _release_file_lock(f)
            else:
                print("⚠️  Could not acquire file lock for saving session")
                return False
        
        # Atomic rename (works on both Windows and Unix)
        if os.path.exists(SESSION_FILE):
            os.remove(SESSION_FILE)  # Windows requires explicit removal
        os.rename(temp_file, SESSION_FILE)
        return True
    except Exception as e:
        print(f"❌ Failed to save session to file: {e}")
        return False


def load_session_from_file() -> Optional[SingleSession]:
    """
    Load session from pickle file with file locking (cross-platform).
    
    Returns:
        SingleSession if successful and valid, None otherwise
    """
    if not os.path.exists(SESSION_FILE):
        return None
    
    try:
        with open(SESSION_FILE, "rb") as f:
            if _acquire_file_lock(f, timeout=5.0):
                session = pickle.load(f)
                _release_file_lock(f)
                
                # Ensure it's a SingleSession instance
                if not isinstance(session, SingleSession):
                    print("⚠️  Loaded session is not a SingleSession instance")
                    return None
                
                # Update the singleton instance
                with SingleSession._lock:
                    SingleSession._instance = session
                    SingleSession._initialized = True
                
                return session
            else:
                print("⚠️  Could not acquire file lock for loading session")
                return None
    except Exception as e:
        print(f"⚠️  Failed to load session from file: {e}")
        return None


def get_credentials():
    credential_email = os.environ.get('BRAIN_CREDENTIAL_EMAIL')
    credential_password = os.environ.get('BRAIN_CREDENTIAL_PASSWORD')
    cred_dir = os.path.join(os.path.expanduser("~"), "secrets")
    cred_path = os.path.join(cred_dir, "platform-brain.json")

    if Path(cred_path).exists() and os.path.getsize(cred_path) > 2:
        with open(cred_path) as f:
            data = json.loads(f.read())
    else:
        os.makedirs(cred_dir, exist_ok=True)
        if credential_email and credential_password:
            email, password = credential_email, credential_password
        else:
            email = input("Email:\n")
            password = getpass.getpass(prompt="Password:")
        data = {"email": email, "password": password}
        with open(cred_path, "w") as f:
            json.dump(data, f)
    return data["email"], data["password"]


def start_session(*, save_to_file: bool = True) -> SingleSession | None:
    """
    콘솔 기반 persona 인증(3분 TTL, 'exit' 가능).
    완료된 SingleSession 또는 None 반환.
    
    Args:
        save_to_file: If True, save session to file after successful authentication
    """
    LINK_TTL_SEC = 180

    def _new():
        s = SingleSession()
        s.auth = get_credentials()
        return s

    s = _new()
    auth_url = BRAIN_API_URL + "/authentication"

    while True:
        r = s.post(auth_url)
        if r.status_code != requests.status_codes.codes.unauthorized:
            # 인증 성공
            if save_to_file:
                save_session_to_file(s)
            return s

        if r.headers.get("WWW-Authenticate") != "persona":
            print("\nIncorrect email or password\n")
            try:
                with open(os.path.join(os.path.expanduser("~"), "secrets", "platform-brain.json"), "w") as f:
                    json.dump({}, f)
            except Exception:
                pass
            s = _new()
            continue

        persona_rel = r.headers.get("Location")
        if not persona_rel:
            print("Persona flow missing Location header.")
            return None

        persona_url = urljoin(r.url, persona_rel)
        issued_at = time.time()

        print(
            "Complete biometrics authentication and press Enter.\n"
            "Type 'exit' and press Enter to cancel.\n"
            f"Biometrics link:\n{persona_url}\n"
        )
        try:
            s.post(persona_url)
        except Exception:
            pass

        while True:
            user = input("Press Enter after completing biometrics (or type 'exit'): ").strip().lower()
            if user == "exit":
                return None
            if time.time() - issued_at > LINK_TTL_SEC:
                print("Biometrics link expired (over 3 minutes).")
                return None
            try:
                resp = s.post(persona_url)
                if resp.status_code == 201:
                    # 인증 성공
                    if save_to_file:
                        save_session_to_file(s)
                    return s
            except Exception:
                pass
            print("Biometrics not complete yet. Try again, or type 'exit' to cancel.")


def wait_for_auth(*, save_to_file: bool = True) -> SingleSession | int | None:
    """
    텔레그램 버튼 UX로 원격 인증.
    - 취소: -1
    - 실패/타임아웃: None
    - 성공: SingleSession
    
    Args:
        save_to_file: If True, save session to file after successful authentication
    """
    kb = {"inline_keyboard": [[
        {"text": "✅ 확인", "callback_data": "confirm_auth"},
        {"text": "❌ 취소", "callback_data": "cancel_auth"},
    ]]}
    send_telegram_message("⏳ *세션 인증이 만료되었습니다.*\n\n인증을 진행하시려면 버튼을 선택해주세요.", kb)

    action = wait_for_user_confirmation()
    if action == "cancel":
        send_telegram_message("🚫 인증 요청이 취소되었습니다.")
        print("🚫 사용자 요청으로 인증이 취소되었습니다.")
        return -1

    s = SingleSession()
    s.auth = get_credentials()
    r = s.post(BRAIN_API_URL + "/authentication")

    if r.status_code == requests.status_codes.codes.unauthorized and "WWW-Authenticate" in r.headers:
        auth_url = urljoin(r.url, r.headers["Location"])
        print(f"✅ 생성된 인증 URL: {auth_url}")
    else:
        send_telegram_message("❌ 인증 URL을 생성하는 데 실패했습니다.")
        return None

    resp = send_telegram_message(f"🔐 *얼굴 인증을 진행해주세요:*\n\n[인증 링크]({auth_url})")
    if "ok" in resp and not resp["ok"]:
        print(f"❌ 텔레그램 메시지 전송 실패: {resp}")

    start_t = time.time()
    while True:
        r2 = s.post(auth_url)
        if r2.status_code == 201:
            send_telegram_message("✅ 얼굴 인증 완료! 세션이 갱신되었습니다.")
            print("✅ 얼굴 인증 완료! 세션 갱신")
            
            # 인증 성공 시 파일에 저장
            if save_to_file:
                save_session_to_file(s)
            
            return s
        time.sleep(20)
        if time.time() - start_t > 200:
            send_telegram_message("⏱️ 시간 만료")
            return None


def check_session_timeout(s: SingleSession) -> int:
    """
    /authentication으로 남은 시간(초) 조회. 실패 시 0.
    """
    try:
        r = s.get(BRAIN_API_URL + "/authentication").json()
        return r["token"]["expiry"]
    except Exception:
        return 0