"""数据库连接与会话管理。"""
from __future__ import annotations

import importlib.util
import logging
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import AsyncGenerator, Generator, Optional

from sqlalchemy import MetaData, create_engine, inspect, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from .config import db_config, settings

logger = logging.getLogger(__name__)

# 统一命名约定，方便 Alembic 和表结构演进。
metadata = MetaData(
    naming_convention={
        "ix": "ix_%(column_0_label)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    }
)

Base = declarative_base(metadata=metadata)

# 开发环境兜底数据库。MySQL 驱动缺失时，至少让项目还能本地启动和做模型调试。
_DEFAULT_SQLITE_URL = f"sqlite:///{(Path(__file__).resolve().parent.parent / 'agent.db').as_posix()}"


def _has_module(module_name: str) -> bool:
    """判断依赖是否存在，避免导入阶段直接炸掉。"""
    return importlib.util.find_spec(module_name) is not None


def _resolve_sync_database_url() -> str:
    """解析同步数据库地址；缺少 MySQL 驱动时回退到 SQLite。"""
    url = settings.DATABASE_URL.strip()

    if url.startswith("sqlite://"):
        return url

    if url.startswith("mysql+pymysql://") and not _has_module("pymysql"):
        logger.warning("未检测到 pymysql，数据库回退到本地 SQLite: %s", _DEFAULT_SQLITE_URL)
        return _DEFAULT_SQLITE_URL

    return url


def _resolve_async_database_url(sync_url: str) -> Optional[str]:
    """解析异步数据库地址；若缺少驱动则直接关闭异步支持。"""
    if sync_url.startswith("sqlite://"):
        if _has_module("aiosqlite"):
            return sync_url.replace("sqlite:///", "sqlite+aiosqlite:///", 1)
        return None

    if sync_url.startswith("mysql+pymysql://"):
        if _has_module("aiomysql"):
            return sync_url.replace("mysql+pymysql://", "mysql+aiomysql://", 1)
        return None

    if sync_url.startswith("mysql+aiomysql://") and _has_module("aiomysql"):
        return sync_url

    return None


def _build_engine_options(database_url: str) -> dict:
    """按数据库类型构建 engine 参数。"""
    if database_url.startswith("sqlite://"):
        return {
            "connect_args": {"check_same_thread": False},
            "echo": settings.DEBUG,
        }

    return {
        "echo": settings.DEBUG,
        "pool_pre_ping": True,
        "pool_recycle": 3600,
        "pool_size": 10,
        "max_overflow": 20,
        "connect_args": {"charset": "utf8mb4"},
    }


SYNC_DATABASE_URL = _resolve_sync_database_url()
ASYNC_DATABASE_URL = _resolve_async_database_url(SYNC_DATABASE_URL)

# 同步数据库引擎始终可用，保证模型导入和基础功能可运行。
engine = create_engine(SYNC_DATABASE_URL, **_build_engine_options(SYNC_DATABASE_URL))

# 异步引擎属于可选能力；没有驱动时先保持为 None。
async_engine = create_async_engine(ASYNC_DATABASE_URL, **_build_engine_options(ASYNC_DATABASE_URL)) if ASYNC_DATABASE_URL else None

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)

AsyncSessionLocal: Optional[async_sessionmaker[AsyncSession]] = (
    async_sessionmaker(
        bind=async_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )
    if async_engine is not None
    else None
)


def get_db() -> Generator[Session, None, None]:
    """获取同步数据库会话。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def get_db_context() -> Generator[Session, None, None]:
    """带提交语义的同步数据库会话上下文。"""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


async def get_async_db() -> AsyncGenerator[AsyncSession, None]:
    """获取异步数据库会话。"""
    if AsyncSessionLocal is None:
        raise RuntimeError("异步数据库驱动未安装，无法使用 get_async_db()")

    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


@asynccontextmanager
async def get_async_db_context() -> AsyncGenerator[AsyncSession, None]:
    """带提交语义的异步数据库会话上下文。"""
    if AsyncSessionLocal is None:
        raise RuntimeError("异步数据库驱动未安装，无法使用 get_async_db_context()")

    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


def init_db() -> None:
    """初始化同步数据库表结构。"""
    Base.metadata.create_all(bind=engine)


async def init_async_db() -> None:
    """初始化异步数据库表结构。"""
    if async_engine is None:
        raise RuntimeError("异步数据库驱动未安装，无法初始化异步数据库")

    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


def drop_db() -> None:
    """删除同步数据库表。"""
    Base.metadata.drop_all(bind=engine)


async def drop_async_db() -> None:
    """删除异步数据库表。"""
    if async_engine is None:
        raise RuntimeError("异步数据库驱动未安装，无法删除异步数据库")

    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


class DatabaseManager:
    """数据库管理辅助工具。"""

    @staticmethod
    def test_connection() -> bool:
        """测试同步数据库连接。"""
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except Exception as exc:
            logger.exception("数据库连接测试失败")
            print(f"数据库连接失败: {exc}")
            return False

    @staticmethod
    async def test_async_connection() -> bool:
        """测试异步数据库连接。"""
        if async_engine is None:
            print("异步数据库驱动未安装，跳过异步连接测试")
            return False

        try:
            async with async_engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True
        except Exception as exc:
            logger.exception("异步数据库连接测试失败")
            print(f"异步数据库连接失败: {exc}")
            return False

    @staticmethod
    def get_table_names() -> list:
        """获取当前数据库中的所有表名。"""
        return inspect(engine).get_table_names()

    @staticmethod
    def execute_sql(sql: str):
        """执行一段 SQL，用于调试和维护。"""
        with engine.connect() as conn:
            result = conn.execute(text(sql))
            conn.commit()
            return result


__all__ = [
    "engine",
    "async_engine",
    "SessionLocal",
    "AsyncSessionLocal",
    "Base",
    "metadata",
    "get_db",
    "get_db_context",
    "get_async_db",
    "get_async_db_context",
    "init_db",
    "init_async_db",
    "drop_db",
    "drop_async_db",
    "DatabaseManager",
]
