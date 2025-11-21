# auth/session.py
from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Literal, Optional
import time, datetime, jwt

from .backend import (
    SingleSession, 
    start_session, 
    wait_for_auth, 
    check_session_timeout,
    load_session_from_file,
    save_session_to_file
)

RefreshMode = Literal["stop", "immediate", "message"]

@dataclass(slots=True)
class _State:
    s: SingleSession | None = None

class _SessionManager:
    def __init__(self) -> None:
        # SingleSession이 자체 락을 관리하므로, 여기서는 상태 관리만
        self._state = _State()
        self._refresh_mode: RefreshMode = "message"
        self._auto_save: bool = True  # 자동 저장 여부

    # ---- public: refresh mode 관리 ----
    def set_refresh_mode(self, mode: RefreshMode) -> None:
        self._refresh_mode = mode

    def get_refresh_mode(self) -> RefreshMode:
        return self._refresh_mode

    def set_auto_save(self, enabled: bool) -> None:
        """Enable/disable automatic session saving to file."""
        self._auto_save = enabled

    def get_auto_save(self) -> bool:
        return self._auto_save

    # --- JWT 남은 시간 계산 ---
    def _jwt_exp_remaining(self, s: SingleSession | None) -> int | None:
        if s is None:
            return None
        try:
            token = s.cookies.get_dict().get("t")
            if not token:
                return None
            decoded = jwt.decode(token, options={"verify_signature": False})
            exp_ts = int(decoded.get("exp", 0))
            if exp_ts <= 0:
                return None
            now = int(time.time())
            return max(0, exp_ts - now)
        except Exception:
            return None

    # --- 공개: is_auth ---
    def is_auth(self, s: SingleSession | None = None, *, print_time: bool = False, min_remaining: int = 1200) -> bool:
        if s is None:
            s = self._state.s
        remaining = self._jwt_exp_remaining(s)
        if remaining is None:
            return False
        if print_time:
            utc = datetime.datetime.utcfromtimestamp(int(time.time()) + remaining)
            kst = utc + datetime.timedelta(hours=9)
            print("Expiration time: ", kst.strftime("%Y-%m-%d %H:%M:%S"))
        return remaining > min_remaining

    # --- 내부: 상태 검사 ---
    def _is_valid_unlocked(self) -> bool:
        return self.is_auth(self._state.s, print_time=False)

    # --- get/set ---
    def get(self) -> SingleSession | None:
        return self._state.s

    def set(self, s: SingleSession) -> None:
        self._state.s = s
        # 자동 저장이 활성화되어 있으면 파일에 저장
        if self._auto_save:
            save_session_to_file(s)

    # --- 외부용 유효성 ---
    def is_valid(self) -> bool:
        return self._is_valid_unlocked()

    # --- 파일에서 로드 시도 ---
    def load_from_file(self) -> bool:
        """
        Try to load session from file.
        
        Returns:
            True if loaded and valid, False otherwise
        """
        loaded_session = load_session_from_file()
        if loaded_session is None:
            return False
        
        # 로드된 세션이 유효한지 확인
        if self.is_auth(loaded_session, print_time=False):
            self._state.s = loaded_session
            print("✅ Loaded valid session from file")
            return True
        else:
            print("⚠️  Loaded session from file but it's expired")
            return False

    # --- 보장 획득 ---
    def ensure(self, *, refresh_mode: Optional[RefreshMode] = None, try_file_first: bool = True) -> SingleSession | None:
        """
        Ensure we have a valid session, with multi-process support.
        
        Args:
            refresh_mode: Override default refresh mode
            try_file_first: Try loading from file before creating new session
        
        Returns:
            Valid SingleSession or None
        """
        # 1. 메모리에 있는 세션이 유효한지 확인
        if self._is_valid_unlocked():
            return self._state.s
        
        # 2. 파일에서 로드 시도 (다른 프로세스가 갱신했을 수 있음)
        if try_file_first and self.load_from_file():
            return self._state.s
        
        # 3. 재로그인 필요 - 락 사용
        with SingleSession.get_relogin_lock():
            # Double-check: 다른 스레드/프로세스가 이미 갱신했을 수 있음
            if self._is_valid_unlocked():
                return self._state.s
            
            # 파일에서 다시 한번 확인
            if try_file_first and self.load_from_file():
                return self._state.s
            
            # 재로그인 수행
            return self.refresh(refresh_mode=refresh_mode)

    # --- 갱신 ---
    def refresh(self, *, refresh_mode: Optional[RefreshMode] = None) -> SingleSession | None:
        """
        Refresh the session with authentication.
        
        Args:
            refresh_mode: Override default refresh mode
        
        Returns:
            New SingleSession or None
        """
        mode = refresh_mode or self.get_refresh_mode()

        if mode == "stop":
            raise RuntimeError("Session expired and refresh_mode='stop'.")

        s_new: SingleSession | int | None
        if mode == "immediate":
            s_new = start_session(save_to_file=self._auto_save)
        elif mode == "message":
            s_new = wait_for_auth(save_to_file=self._auto_save)
            if s_new == -1:
                s_new = None
        else:
            raise ValueError(f"Unknown refresh_mode: {mode}")

        if s_new is None or isinstance(s_new, int):
            return None

        self._state.s = s_new
        # set()을 통하지 않고 직접 할당했으므로, 명시적으로 저장
        if self._auto_save:
            save_session_to_file(s_new)
        
        return s_new

    # --- 남은 시간(엔드포인트 기반) ---
    def time_left_seconds(self) -> int | None:
        s = self.get()
        if s is None:
            return None
        try:
            left = int(check_session_timeout(s))
            return left if left > 0 else 0
        except Exception:
            return None

# 싱글톤 & 헬퍼
session = _SessionManager()

def get_s(*, refresh_mode: Optional[RefreshMode] = None, try_file_first: bool = True) -> SingleSession | None:
    """
    Get a valid session, trying to load from file first for multi-process support.
    
    Args:
        refresh_mode: Override default refresh mode
        try_file_first: Try loading from shared file before creating new session
    
    Returns:
        Valid SingleSession or None
    """
    return session.ensure(refresh_mode=refresh_mode, try_file_first=try_file_first)

def set_s(s: SingleSession) -> None:
    """Set the session and save to file if auto_save is enabled."""
    session.set(s)

def load_s() -> bool:
    """
    Manually load session from file.
    
    Returns:
        True if loaded and valid, False otherwise
    """
    return session.load_from_file()

def is_auth(s: SingleSession | None = None, *, print_time: bool = False, min_remaining: int = 1200) -> bool:
    """
    Check if a session is authenticated and valid.
    
    Args:
        s: Session to check. If None, checks the current session.
        print_time: If True, prints the expiration time in KST.
        min_remaining: Minimum seconds remaining to consider valid (default: 1200 = 20 minutes)
    
    Returns:
        True if session is valid with sufficient time remaining, False otherwise
    
    Examples:
        >>> from auth.session import get_s, is_auth
        >>> s = get_s()
        >>> if is_auth():
        ...     print("Session is valid")
        >>> 
        >>> # With time display
        >>> is_auth(print_time=True)
        Expiration time: 2025-11-11 15:30:00
        True
        >>>
        >>> # Check specific session
        >>> is_auth(s, min_remaining=600)  # Require at least 10 minutes
        True
    """
    return session.is_auth(s=s, print_time=print_time, min_remaining=min_remaining)