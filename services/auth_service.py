"""Authentication service."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import logging
import secrets
import time
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlparse

try:
    import jwt
except ImportError:  # pragma: no cover - 可选依赖未安装时先让服务模块可导入
    jwt = None  # type: ignore[assignment]
try:
    import bcrypt
except ImportError:  # pragma: no cover - 可选依赖未安装时使用清晰报错
    bcrypt = None  # type: ignore[assignment]
try:
    import redis
    from redis.exceptions import RedisError
except ImportError:  # pragma: no cover - 可选依赖未安装时使用内存兜底
    redis = None  # type: ignore[assignment]

    class RedisError(Exception):
        """Redis 不可用时的兼容异常。"""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.config import Settings, get_settings

logger = logging.getLogger(__name__)


class _MemoryRedis:
    """Redis 缺失时的轻量内存兜底实现。"""

    def __init__(self) -> None:
        self._store: Dict[str, Tuple[Any, Optional[float]]] = {}

    def ping(self) -> bool:
        return True

    def setex(self, key: str, ttl: int, value: Any) -> None:
        expire_at = time.time() + max(1, int(ttl))
        self._store[key] = (value, expire_at)

    def get(self, key: str) -> Any:
        item = self._store.get(key)
        if not item:
            return None

        value, expire_at = item
        if expire_at is not None and expire_at < time.time():
            self._store.pop(key, None)
            return None

        return value

    def getdel(self, key: str) -> Any:
        value = self.get(key)
        self._store.pop(key, None)
        return value

    def eval(self, script: str, numkeys: int, key: str) -> Any:
        # 这个兜底只需要支持 getdel 场景。
        return self.getdel(key)

    def delete(self, key: str) -> int:
        return 1 if self._store.pop(key, None) is not None else 0

    def exists(self, key: str) -> int:
        return 1 if self.get(key) is not None else 0

    def close(self) -> None:
        return None


@dataclass(frozen=True)
class TokenPair:
    access_token: str
    refresh_token: str


class AuthService:
    """User authentication helper built on bcrypt, JWT, and Redis."""

    def __init__(
        self,
        db: Session,
        redis_client: Optional[redis.Redis] = None,
        settings: Optional[Settings] = None,
    ) -> None:
        self.db = db
        self.settings = settings or get_settings()

        self._jwt_secret = (self.settings.JWT_SECRET or self.settings.SECRET_KEY or "").strip()
        if not self._jwt_secret:
            raise RuntimeError("JWT_SECRET or SECRET_KEY is required")

        self._jwt_algorithm = self.settings.JWT_ALGORITHM or "HS256"
        self._access_ttl_seconds = max(60, int(self.settings.ACCESS_TOKEN_TTL_SECONDS))
        self._refresh_ttl_seconds = max(60, int(self.settings.REFRESH_TOKEN_TTL_SECONDS))
        self._return_temp_password = bool(self.settings.RETURN_TEMP_PASSWORD)

        self.redis = redis_client or self._create_redis_client(self.settings.REDIS_URL)

        # Lua script used to atomically GET and DEL refresh tokens.
        self._lua_getdel = """
        local v = redis.call('GET', KEYS[1])
        if not v then
            return nil
        end
        redis.call('DEL', KEYS[1])
        return v
        """

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_email(email: str) -> str:
        return (email or "").strip().lower()

    @staticmethod
    def _normalize_account(account: str) -> str:
        return (account or "").strip()

    @staticmethod
    def _create_redis_client(redis_url: str) -> redis.Redis:
        if redis is None:
            return _MemoryRedis()

        parsed = urlparse(redis_url)
        if parsed.scheme not in {"redis", "rediss"}:
            raise ValueError(f"Unsupported Redis URL scheme: {parsed.scheme or '<empty>'}")

        client_kwargs: Dict[str, Any] = {
            "host": parsed.hostname or "localhost",
            "port": parsed.port or 6379,
            "db": int(parsed.path.lstrip("/") or 0),
            "charset": "utf-8",
            "errors": "strict",
        }
        if parsed.password:
            client_kwargs["password"] = parsed.password

        try:
            client = redis.Redis(**client_kwargs)
            client.ping()
            return client
        except Exception as exc:
            logger.warning("Redis 客户端不可用，回退到内存存储: %s", exc)
            return _MemoryRedis()

    @staticmethod
    def _redis_text(value: Any) -> Any:
        if isinstance(value, bytes):
            return value.decode("utf-8")
        return value

    @staticmethod
    def _now() -> int:
        return int(time.time())

    @staticmethod
    def _role_value(user: Any) -> Any:
        role = getattr(user, "role", None)
        return role.value if hasattr(role, "value") else role

    @staticmethod
    def _password_to_bcrypt_bytes(password: str) -> bytes:
        password_bytes = (password or "").encode("utf-8")
        if len(password_bytes) > 72:
            raise ValueError("密码过长，bcrypt 最多支持 72 字节")
        return password_bytes

    def _hash_password_bcrypt(self, password: str) -> str:
        if bcrypt is None:
            raise RuntimeError("bcrypt 未安装，无法生成密码哈希")

        password_bytes = self._password_to_bcrypt_bytes(password)
        return bcrypt.hashpw(password_bytes, bcrypt.gensalt()).decode("utf-8")

    def _verify_password_bcrypt(self, password: str, stored_hash: str) -> bool:
        try:
            if bcrypt is None:
                return False

            password_bytes = self._password_to_bcrypt_bytes(password)
            return bcrypt.checkpw(password_bytes, stored_hash.encode("utf-8"))
        except Exception:
            return False

    @staticmethod
    def _verify_password_legacy_sha256(password: str, stored_password: str) -> bool:
        # Legacy format: salt:sha256(password + salt)
        if ":" not in stored_password:
            return False
        salt, hashed = stored_password.split(":", 1)
        computed = hashlib.sha256((password + salt).encode("utf-8")).hexdigest()
        return computed == hashed

    def _maybe_migrate_password_to_bcrypt(self, user: Any, password: str) -> bool:
        """Return True when the password is valid and migrate legacy hashes when needed."""
        stored = getattr(user, "password", "") or ""

        if stored.startswith("$2"):
            return self._verify_password_bcrypt(password, stored)

        if ":" in stored and self._verify_password_legacy_sha256(password, stored):
            try:
                user.password = self._hash_password_bcrypt(password)
                self.db.commit()
            except Exception:
                self.db.rollback()
            return True

        return False

    def _build_user_dict(self, user: Any) -> Dict[str, Any]:
        return {
            "id": user.id,
            "account": getattr(user, "account", None),
            "email": getattr(user, "email", None),
            "name": getattr(user, "name", None),
            "role": self._role_value(user),
            "is_active": getattr(user, "is_active", None),
        }

    def _build_success_response(
        self,
        user: Optional[Any],
        token: Optional[str],
        message: str,
        refresh_token: Optional[str] = None,
        extra: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        response: Dict[str, Any] = {
            "success": True,
            "message": message,
            "token": token,
        }
        if user is not None:
            response["user"] = self._build_user_dict(user)
        if refresh_token is not None:
            response["refresh_token"] = refresh_token
        if extra:
            response.update(extra)
        return response

    @staticmethod
    def _build_error_response(error: str) -> Dict[str, Any]:
        return {"success": False, "error": error}

    # ------------------------------------------------------------------
    # Database helpers
    # ------------------------------------------------------------------

    def _get_user_by_account_or_email(self, account_or_email: str) -> Optional[Any]:
        from models.user import User

        value = (account_or_email or "").strip()
        if not value:
            return None

        if "@" in value:
            value = value.lower()

        return self.db.query(User).filter((User.account == value) | (User.email == value)).first()

    def get_user_by_account_or_email(self, account_or_email: str) -> Optional[Any]:
        return self._get_user_by_account_or_email(account_or_email)

    def get_user_by_id(self, user_id: int) -> Optional[Any]:
        from models.user import User

        return self.db.query(User).filter(User.id == user_id).first()

    def get_user_by_email(self, email: str) -> Optional[Any]:
        from models.user import User

        return self.db.query(User).filter(User.email == self._normalize_email(email)).first()

    # ------------------------------------------------------------------
    # JWT + Redis helpers
    # ------------------------------------------------------------------

    def _encode_jwt(self, payload: Dict[str, Any]) -> str:
        if jwt is None:
            raise RuntimeError("PyJWT 未安装，无法生成 JWT")
        token = jwt.encode(payload, self._jwt_secret, algorithm=self._jwt_algorithm)
        if isinstance(token, bytes):
            return token.decode("utf-8")
        return token

    def _decode_jwt(self, token: str, verify_exp: bool = True) -> Optional[Dict[str, Any]]:
        if jwt is None:
            raise RuntimeError("PyJWT 未安装，无法解析 JWT")
        try:
            return jwt.decode(
                token,
                self._jwt_secret,
                algorithms=[self._jwt_algorithm],
                options={"verify_exp": verify_exp},
            )
        except jwt.ExpiredSignatureError:
            return None
        except jwt.InvalidTokenError:
            return None

    @staticmethod
    def _access_blacklist_key(jti: str) -> str:
        return f"auth:blacklist:access:{jti}"

    @staticmethod
    def _refresh_key(jti: str) -> str:
        return f"auth:refresh:{jti}"

    def _blacklist_access_jti(self, jti: str, ttl_seconds: int) -> None:
        ttl = max(1, int(ttl_seconds))
        self.redis.setex(self._access_blacklist_key(jti), ttl, "1")

    def _is_access_blacklisted(self, jti: str) -> bool:
        return self._redis_text(self.redis.get(self._access_blacklist_key(jti))) is not None

    def _issue_access_token(self, user: Any) -> Tuple[str, Dict[str, Any]]:
        now = self._now()
        jti = secrets.token_urlsafe(16)
        payload = {
            "sub": str(user.id),
            "email": getattr(user, "email", None),
            "type": "access",
            "jti": jti,
            "iat": now,
            "exp": now + self._access_ttl_seconds,
        }
        token = self._encode_jwt(payload)
        return token, payload

    def _issue_refresh_token(self, user_id: int) -> Tuple[str, Dict[str, Any]]:
        now = self._now()
        jti = secrets.token_urlsafe(24)
        payload = {
            "sub": str(user_id),
            "type": "refresh",
            "jti": jti,
            "iat": now,
            "exp": now + self._refresh_ttl_seconds,
        }
        token = self._encode_jwt(payload)
        self.redis.setex(self._refresh_key(jti), self._refresh_ttl_seconds, str(user_id))
        return token, payload

    def _issue_token_pair(self, user: Any) -> TokenPair:
        access_token, _ = self._issue_access_token(user)
        refresh_token, _ = self._issue_refresh_token(user.id)
        return TokenPair(access_token=access_token, refresh_token=refresh_token)

    def _validate_access_token(self, token: str) -> Optional[Dict[str, Any]]:
        payload = self._decode_jwt(token, verify_exp=True)
        if not payload or payload.get("type") != "access":
            return None

        jti = payload.get("jti")
        if not jti or self._is_access_blacklisted(jti):
            return None
        return payload

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def register(self, account: str, email: str, password: str, name: Optional[str] = None) -> Dict[str, Any]:
        """Register a new user and return an access/refresh token pair."""
        try:
            from models.user import User, UserRole

            account_n = self._normalize_account(account)
            email_n = self._normalize_email(email)

            if not account_n or not email_n or not password:
                return self._build_error_response("参数不完整")

            if self._get_user_by_account_or_email(email_n):
                return self._build_error_response("该邮箱已被注册")
            if self._get_user_by_account_or_email(account_n):
                return self._build_error_response("该账号已被使用")

            user = User(
                account=account_n,
                email=email_n,
                password=self._hash_password_bcrypt(password),
                name=(name or account_n).strip(),
                role=UserRole.USER,
            )

            self.db.add(user)
            self.db.commit()
            self.db.refresh(user)

            try:
                pair = self._issue_token_pair(user)
            except Exception:
                # Keep the database clean if token issuance fails after user creation.
                self.db.delete(user)
                self.db.commit()
                raise

            return self._build_success_response(
                user,
                pair.access_token,
                "注册成功",
                refresh_token=pair.refresh_token,
                extra={
                    "access_expires_in": self._access_ttl_seconds,
                    "refresh_expires_in": self._refresh_ttl_seconds,
                },
            )

        except IntegrityError:
            self.db.rollback()
            return self._build_error_response("账号或邮箱已被使用")
        except Exception as exc:
            self.db.rollback()
            logger.exception("注册失败")
            return self._build_error_response(f"注册失败: {exc}")

    def login(self, account: str, password: str) -> Dict[str, Any]:
        """Authenticate by account or email and return a new token pair."""
        try:
            identifier = (account or "").strip()
            if not identifier or not password:
                return self._build_error_response("参数不完整")

            user = self._get_user_by_account_or_email(identifier)
            if not user or not getattr(user, "is_active", True):
                return self._build_error_response("账号或密码错误")

            if not self._maybe_migrate_password_to_bcrypt(user, password):
                return self._build_error_response("账号或密码错误")

            pair = self._issue_token_pair(user)
            return self._build_success_response(
                user,
                pair.access_token,
                "登录成功",
                refresh_token=pair.refresh_token,
                extra={
                    "access_expires_in": self._access_ttl_seconds,
                    "refresh_expires_in": self._refresh_ttl_seconds,
                },
            )

        except Exception as exc:
            logger.exception("登录失败")
            return self._build_error_response(f"登录失败: {exc}")

    def refresh(self, refresh_token: str) -> Dict[str, Any]:
        """Rotate refresh token and return a fresh token pair."""
        try:
            payload = self._decode_jwt(refresh_token, verify_exp=True)
            if not payload or payload.get("type") != "refresh":
                return self._build_error_response("Refresh Token 无效或已过期")

            jti = payload.get("jti")
            sub = payload.get("sub")
            if not jti or not sub:
                return self._build_error_response("Refresh Token 无效或已过期")

            key = self._refresh_key(jti)
            try:
                if hasattr(self.redis, "getdel"):
                    user_id_str = self.redis.getdel(key)
                else:
                    user_id_str = self.redis.eval(self._lua_getdel, 1, key)
            except RedisError:
                logger.exception("Refresh token lookup failed")
                return self._build_error_response("刷新失败，请稍后重试")

            user_id_str = self._redis_text(user_id_str)
            if not user_id_str:
                return self._build_error_response("Refresh Token 无效或已失效")

            if str(sub) != str(user_id_str):
                return self._build_error_response("Refresh Token 无效")

            user = self.get_user_by_id(int(user_id_str))
            if not user or not getattr(user, "is_active", True):
                return self._build_error_response("用户不存在或已被禁用")

            pair = self._issue_token_pair(user)
            return self._build_success_response(
                user,
                pair.access_token,
                "刷新成功",
                refresh_token=pair.refresh_token,
                extra={
                    "access_expires_in": self._access_ttl_seconds,
                    "refresh_expires_in": self._refresh_ttl_seconds,
                },
            )

        except Exception as exc:
            logger.exception("刷新失败")
            return self._build_error_response(f"刷新失败: {exc}")

    def logout(self, token: str) -> Dict[str, Any]:
        """Blacklist the current access token until it expires."""
        try:
            payload = self._decode_jwt(token, verify_exp=False)
            if not payload or payload.get("type") != "access":
                return self._build_error_response("Token 无效")

            jti = payload.get("jti")
            exp = payload.get("exp")
            if not jti or not exp:
                return self._build_error_response("Token 无效")

            ttl = int(exp) - self._now()
            self._blacklist_access_jti(jti, ttl_seconds=max(60, ttl))
            return {"success": True, "message": "登出成功"}

        except RedisError:
            logger.exception("登出失败")
            return self._build_error_response("登出失败，请稍后重试")
        except Exception as exc:
            logger.exception("登出失败")
            return self._build_error_response(f"登出失败: {exc}")

    def verify_token(self, token: str) -> Dict[str, Any]:
        """Validate an access token and return the associated user info."""
        try:
            payload = self._validate_access_token(token)
            if not payload:
                return self._build_error_response("Token 无效或已过期")

            user_id = int(payload["sub"])
            user = self.get_user_by_id(user_id)
            if not user or not getattr(user, "is_active", True):
                return self._build_error_response("用户不存在或已被禁用")

            return self._build_success_response(user, None, "Token 验证成功")

        except Exception as exc:
            logger.exception("Token 验证失败")
            return self._build_error_response(f"Token 验证失败: {exc}")

    def change_password(self, user_id: int, old_password: str, new_password: str) -> Dict[str, Any]:
        """Change password after verifying the current password."""
        try:
            if not old_password or not new_password:
                return self._build_error_response("参数不完整")

            user = self.get_user_by_id(user_id)
            if not user or not getattr(user, "is_active", True):
                return self._build_error_response("用户不存在或已被禁用")

            if not self._maybe_migrate_password_to_bcrypt(user, old_password):
                return self._build_error_response("旧密码错误")

            user.password = self._hash_password_bcrypt(new_password)
            self.db.commit()
            return {"success": True, "message": "密码修改成功"}

        except Exception as exc:
            self.db.rollback()
            logger.exception("修改密码失败")
            return self._build_error_response(f"修改密码失败: {exc}")

    def reset_password(self, email: str) -> Dict[str, Any]:
        """Generate a temporary password and store its bcrypt hash."""
        try:
            from models.user import User

            email_n = self._normalize_email(email)
            if not email_n:
                return self._build_error_response("参数不完整")

            user = self.db.query(User).filter(User.email == email_n).first()
            if not user or not getattr(user, "is_active", True):
                return self._build_error_response("该邮箱未注册")

            temp_password = secrets.token_urlsafe(8)
            user.password = self._hash_password_bcrypt(temp_password)
            self.db.commit()

            response: Dict[str, Any] = {"success": True, "message": "临时密码已生成"}
            if self._return_temp_password:
                response["temp_password"] = temp_password
            return response

        except Exception as exc:
            self.db.rollback()
            logger.exception("重置密码失败")
            return self._build_error_response(f"重置密码失败: {exc}")

    def update_user_profile(
        self,
        user_id: int,
        name: Optional[str] = None,
        email: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Update profile information for an existing user."""
        try:
            from models.user import User

            user = self.db.query(User).filter(User.id == user_id).first()
            if not user:
                return self._build_error_response("用户不存在")

            if email:
                email_n = self._normalize_email(email)
                if email_n and email_n != getattr(user, "email", None):
                    existing = self.db.query(User).filter(User.email == email_n).first()
                    if existing:
                        return self._build_error_response("该邮箱已被其他用户使用")
                    user.email = email_n

            if name is not None:
                trimmed_name = name.strip()
                if trimmed_name:
                    user.name = trimmed_name

            self.db.commit()
            return self._build_success_response(user, None, "信息更新成功")

        except Exception as exc:
            self.db.rollback()
            logger.exception("更新用户信息失败")
            return self._build_error_response(f"更新用户信息失败: {exc}")


__all__ = ["AuthService", "TokenPair"]
