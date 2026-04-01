"""
用户模型模块

定义用户相关的数据库模型
"""
from datetime import datetime
from enum import Enum as PyEnum

from sqlalchemy import Boolean, Column, DateTime, Enum, Integer, String
from sqlalchemy.orm import relationship

from core.database import Base


class UserRole(str, PyEnum):
    """
    用户角色枚举

    定义用户的权限级别
    """
    ADMIN = "admin"
    """管理员 - 拥有系统管理权限"""

    SUPER_ADMIN = "super_admin"
    """超级管理员 - 拥有最高权限"""

    USER = "user"
    """普通用户 - 拥有基本功能权限"""


class User(Base):
    """
    用户模型

    存储用户基本信息

    Attributes:
        id: 用户唯一标识
        account: 用户账号
        email: 用户邮箱
        password: 加密后的密码
        name: 用户昵称
        role: 用户角色
        is_active: 是否激活
        created_at: 创建时间
        updated_at: 更新时间
        conversations: 用户的对话列表
    """
    __tablename__ = "users"
    """数据库表名"""

    id = Column(Integer, primary_key=True, index=True)
    """用户唯一标识，主键"""

    account = Column(String(255), unique=True, nullable=False, index=True)
    """用户账号，唯一，非空"""

    email = Column(String(255), unique=True, nullable=False, index=True)
    """用户邮箱，唯一，非空"""

    password = Column(String(255), nullable=False)
    """加密后的密码（格式：salt:hash）"""

    name = Column(String(255), nullable=True)
    """用户昵称，可空"""

    role = Column(Enum(UserRole), default=UserRole.USER, nullable=False)
    """用户角色，默认为普通用户"""

    is_active = Column(Boolean, default=True, nullable=False)
    """用户状态，默认激活"""

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    """创建时间"""

    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    """更新时间，自动更新"""

    # 关联关系
    conversations = relationship("Conversation", back_populates="user", cascade="all, delete-orphan")
    """用户的对话列表"""

    def __repr__(self) -> str:
        return f"<User(id={self.id}, account='{self.account}', email='{self.email}', role='{self.role.value}')>"

    def to_dict(self) -> dict:
        """
        转换为字典（不包含敏感信息）

        Returns:
            dict: 用户信息字典
        """
        return {
            "id": self.id,
            "account": self.account,
            "email": self.email,
            "name": self.name,
            "role": self.role.value if hasattr(self.role, 'value') else self.role,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None
        }


# Ensure related mappers are registered even when only models.user is imported.
from . import conversation as _conversation_model  # noqa: E402,F401
