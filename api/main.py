"""FastAPI 应用入口。"""
from __future__ import annotations

import base64
import json
from contextlib import asynccontextmanager
from datetime import datetime
from typing import TYPE_CHECKING, Generator, Optional

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from .dependencies import get_current_user_id
from core.database import SessionLocal
from services import AuthService

from .schemas import (
    AuthResponse,
    ChangePasswordRequest,
    ChatRequest,
    ChatResponse,
    ConversationDetailResponse,
    ConversationMessageResponse,
    ConversationsResponse,
    ConversationSummaryResponse,
    DocumentAnalyzeRequest,
    DocumentAnalyzeResponse,
    EndConversationRequest,
    EndConversationResponse,
    HealthResponse,
    LoginRequest,
    RefreshTokenRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokenRequest,
    UpdateProfileRequest,
)

if TYPE_CHECKING:
    from agent import AgentTeacher

load_dotenv()

ALLOWED_UPLOAD_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/bmp": ".bmp",
    "application/pdf": ".pdf",
}

agent_runtime: Optional["AgentTeacher"] = None
runtime_db_session: Optional[Session] = None

def _build_auth_response_payload(result: dict) -> dict:
    """? AuthService ?????? API ??????"""
    user = result.get("user") or {}
    username = user.get("account") or user.get("name")
    return {
        "success": bool(result.get("success", False)),
        "token": result.get("token"),
        "refresh_token": result.get("refresh_token"),
        "access_expires_in": result.get("access_expires_in"),
        "refresh_expires_in": result.get("refresh_expires_in"),
        "temp_password": result.get("temp_password"),
        "user_id": user.get("id"),
        "username": username,
        "user": user or None,
        "message": result.get("message"),
        "error": result.get("error"),
    }


def _enum_value(value):
    return value.value if hasattr(value, "value") else value


def _serialize_conversation(conversation, message_count: int = 0, last_message_preview: Optional[str] = None) -> ConversationSummaryResponse:
    return ConversationSummaryResponse(
        id=conversation.id,
        title=conversation.title or f"对话 {conversation.id}",
        description=conversation.description,
        status=_enum_value(conversation.status),
        last_message_preview=last_message_preview,
        message_count=message_count,
        total_tokens=conversation.total_tokens or 0,
        created_at=conversation.created_at.isoformat() if conversation.created_at else "",
        updated_at=conversation.updated_at.isoformat() if conversation.updated_at else "",
        ended_at=conversation.ended_at.isoformat() if conversation.ended_at else None,
    )


def _serialize_message(message) -> ConversationMessageResponse:
    return ConversationMessageResponse(
        id=message.id,
        role=_enum_value(message.role),
        content=message.content or "",
        content_type=message.content_type,
        created_at=message.created_at.isoformat() if message.created_at else "",
        model=message.model,
        sources=message.sources,
    )


def get_agent_runtime() -> "AgentTeacher":
    """获取共享运行时，只初始化一次重资源。"""
    global agent_runtime, runtime_db_session

    if agent_runtime is None:
        from agent import AgentTeacher

        runtime_db_session = SessionLocal()
        agent_runtime = AgentTeacher(runtime_db_session)

    return agent_runtime


def get_request_agent() -> Generator["AgentTeacher", None, None]:
    """
    为每个请求提供独立数据库会话的 Agent。

    这里复用共享运行时里的 LLM / RAG / OCR 等大对象，只替换数据库会话，
    避免旧实现里全局复用一个 SQLAlchemy Session 带来的并发风险。
    """
    db = SessionLocal()
    agent = get_agent_runtime().clone_with_db(db)

    try:
        yield agent
    finally:
        agent.release()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """管理应用生命周期。"""
    print("正在启动服务...")
    yield
    print("正在关闭服务...")

    global agent_runtime, runtime_db_session

    if agent_runtime is not None:
        try:
            agent_runtime.shutdown(wait=True)
        except Exception as exc:
            print(f"关闭 Agent 时出错: {exc}")
        finally:
            agent_runtime = None

    if runtime_db_session is not None:
        try:
            runtime_db_session.close()
        except Exception as exc:
            print(f"关闭数据库连接时出错: {exc}")
        finally:
            runtime_db_session = None


app = FastAPI(
    title="AgentTeacher API",
    description="智能教师代理 API，支持 RAG 检索、OCR 文档分析和流式对话。",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", tags=["Root"])
async def root():
    """根路径。"""
    return {
        "message": "AgentTeacher API",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health", response_model=HealthResponse, tags=["Health"])
async def health_check():
    """健康检查。"""
    # 探活接口尽量轻量，不强制初始化整套运行时。
    agent = agent_runtime
    services = {
        "agent": agent is not None,
        "ocr": agent.ocr is not None if agent else False,
        "rag": agent.rag is not None if agent else False,
        "llm": agent.llm is not None if agent else False,
        "redis": agent._redis_client is not None if agent else False,
    }

    return HealthResponse(
        status="ok",
        version="1.0.0",
        timestamp=datetime.now().isoformat(),
        services=services,
    )


@app.post("/api/auth/login", response_model=AuthResponse, tags=["Auth"])
async def login(request: LoginRequest):

    db = SessionLocal()
    try:
        auth_service = AuthService(db)
        result = auth_service.login(
            account=request.get_identifier(),
            password=request.password,
        )
        return AuthResponse(**_build_auth_response_payload(result))
    except Exception as exc:
        return AuthResponse(success=False, error=str(exc))
    finally:
        db.close()


@app.post("/api/auth/register", response_model=AuthResponse, tags=["Auth"])
async def register(request: RegisterRequest):

    db = SessionLocal()
    try:
        auth_service = AuthService(db)
        result = auth_service.register(
            account=request.get_account(),
            email=str(request.email),
            password=request.password,
            name=request.name,
        )
        return AuthResponse(**_build_auth_response_payload(result))
    except Exception as exc:
        db.rollback()
        return AuthResponse(success=False, error=str(exc))
    finally:
        db.close()


@app.post("/api/auth/refresh", response_model=AuthResponse, tags=["Auth"])
async def refresh_token(request: RefreshTokenRequest):
    db = SessionLocal()
    try:
        auth_service = AuthService(db)
        result = auth_service.refresh(refresh_token=request.refresh_token)
        return AuthResponse(**_build_auth_response_payload(result))
    except Exception as exc:
        return AuthResponse(success=False, error=str(exc))
    finally:
        db.close()


@app.post("/api/auth/logout", response_model=AuthResponse, tags=["Auth"])
async def logout(request: TokenRequest):
    db = SessionLocal()
    try:
        auth_service = AuthService(db)
        result = auth_service.logout(token=request.token)
        return AuthResponse(**_build_auth_response_payload(result))
    except Exception as exc:
        return AuthResponse(success=False, error=str(exc))
    finally:
        db.close()


@app.post("/api/auth/verify", response_model=AuthResponse, tags=["Auth"])
async def verify_token(request: TokenRequest):

    db = SessionLocal()
    try:
        auth_service = AuthService(db)
        result = auth_service.verify_token(token=request.token)
        return AuthResponse(**_build_auth_response_payload(result))
    except Exception as exc:
        return AuthResponse(success=False, error=str(exc))
    finally:
        db.close()


@app.post("/api/auth/change-password", response_model=AuthResponse, tags=["Auth"])
async def change_password(request: ChangePasswordRequest):

    db = SessionLocal()
    try:
        auth_service = AuthService(db)
        result = auth_service.change_password(
            user_id=request.user_id,
            old_password=request.old_password,
            new_password=request.new_password,
        )
        return AuthResponse(**_build_auth_response_payload(result))
    except Exception as exc:
        db.rollback()
        return AuthResponse(success=False, error=str(exc))
    finally:
        db.close()


@app.post("/api/auth/reset-password", response_model=AuthResponse, tags=["Auth"])
async def reset_password(request: ResetPasswordRequest):

    db = SessionLocal()
    try:
        auth_service = AuthService(db)
        result = auth_service.reset_password(email=str(request.email))
        return AuthResponse(**_build_auth_response_payload(result))
    except Exception as exc:
        db.rollback()
        return AuthResponse(success=False, error=str(exc))
    finally:
        db.close()


@app.post("/api/auth/update-profile", response_model=AuthResponse, tags=["Auth"])
async def update_profile(request: UpdateProfileRequest):

    db = SessionLocal()
    try:
        auth_service = AuthService(db)
        result = auth_service.update_user_profile(
            user_id=request.user_id,
            name=request.name,
            email=str(request.email) if request.email is not None else None,
        )
        return AuthResponse(**_build_auth_response_payload(result))
    except Exception as exc:
        db.rollback()
        return AuthResponse(success=False, error=str(exc))
    finally:
        db.close()


@app.post("/chat", response_model=ChatResponse, tags=["Chat"])
async def chat(request: ChatRequest, current_user_id: int = Depends(get_current_user_id), agent=Depends(get_request_agent)):
    """非流式对话接口。"""
    try:
        full_answer = ""
        result = None

        for chunk in agent.chat(
            message=request.message,
            user_id=current_user_id,
            conversation_id=request.conversation_id,
            save_to_db=request.save_to_db,
        ):
            if chunk["type"] == "chunk":
                full_answer += chunk["content"]
            elif chunk["type"] == "done":
                result = chunk
            elif chunk["type"] == "error":
                return ChatResponse(success=False, error=chunk.get("error", "未知错误"))

        if result:
            return ChatResponse(
                success=True,
                conversation_id=result.get("conversation_id"),
                answer=full_answer,
                context=result.get("context"),
                sources=result.get("sources"),
                total_docs=result.get("total_docs", 0),
            )

        return ChatResponse(success=False, error="未获取到有效响应")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/chat/stream", tags=["Chat"])
async def chat_stream(request: ChatRequest, current_user_id: int = Depends(get_current_user_id), agent=Depends(get_request_agent)):
    """流式对话接口，返回 SSE。"""

    async def generate():
        try:
            for chunk in agent.chat(
                message=request.message,
                user_id=current_user_id,
                conversation_id=request.conversation_id,
                save_to_db=request.save_to_db,
            ):
                data = json.dumps(chunk, ensure_ascii=False)
                yield f"data: {data}\n\n"
        except Exception as exc:
            error_data = json.dumps({"type": "error", "error": str(exc)}, ensure_ascii=False)
            yield f"data: {error_data}\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/documents/analyze", response_model=DocumentAnalyzeResponse, tags=["Documents"])
async def analyze_document(request: DocumentAnalyzeRequest, current_user_id: int = Depends(get_current_user_id), agent=Depends(get_request_agent)):
    """分析 Base64 文档内容。"""
    if not agent.ocr:
        raise HTTPException(status_code=503, detail="OCR 服务不可用")

    try:
        result = agent.analyze_document_base64(
            base64_content=request.base64_content,
            mime_type=request.mime_type,
            extract_key_fields=request.extract_key_fields,
        )
        return DocumentAnalyzeResponse(**result)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/documents/upload", response_model=DocumentAnalyzeResponse, tags=["Documents"])
async def upload_document(
    current_user_id: int = Depends(get_current_user_id),
    agent=Depends(get_request_agent),
    file: UploadFile = File(..., description="上传的文件"),
    extract_key_fields: bool = Form(default=True, description="是否提取关键字段"),
):
    """上传并分析图片或 PDF 文档。"""
    if not agent.ocr:
        raise HTTPException(status_code=503, detail="OCR 服务不可用")

    if file.content_type not in ALLOWED_UPLOAD_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件类型: {file.content_type}，仅支持 jpg、png、bmp、pdf",
        )

    try:
        content = await file.read()
        base64_content = base64.b64encode(content).decode("utf-8")
        result = agent.analyze_document_base64(
            base64_content=base64_content,
            mime_type=file.content_type,
            extract_key_fields=extract_key_fields,
        )
        return DocumentAnalyzeResponse(**result)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

@app.post("/conversations/end", response_model=EndConversationResponse, tags=["Conversations"])
async def end_conversation(
    request: EndConversationRequest,
    current_user_id: int = Depends(get_current_user_id),
    agent=Depends(get_request_agent),
):
    """结束对话。"""
    try:
        result = agent.end_conversation(
            conversation_id=request.conversation_id,
            user_id=current_user_id,
        )
        return EndConversationResponse(**result)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/conversations", response_model=ConversationsResponse, tags=["Conversations"])
async def list_conversations(current_user_id: int = Depends(get_current_user_id)):
    """List conversations for a user."""
    db = SessionLocal()
    try:
        from models.conversation import Conversation, Message

        conversations = (
            db.query(Conversation)
            .filter(Conversation.user_id == current_user_id)
            .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
            .all()
        )

        items = []
        for conversation in conversations:
            conversation_messages = (
                db.query(Message)
                .filter(Message.conversation_id == conversation.id)
                .order_by(Message.created_at.asc(), Message.id.asc())
                .all()
            )
            last_message_preview = None
            if conversation_messages:
                last_message_preview = (conversation_messages[-1].content or "").strip()[:80] or None

            items.append(
                _serialize_conversation(
                    conversation,
                    message_count=len(conversation_messages),
                    last_message_preview=last_message_preview,
                )
            )

        return ConversationsResponse(success=True, conversations=items)
    except Exception as exc:
        return ConversationsResponse(success=False, error=str(exc), conversations=[])
    finally:
        db.close()


@app.get("/conversations/{conversation_id}", response_model=ConversationDetailResponse, tags=["Conversations"])
async def get_conversation_detail(
    conversation_id: int,
    current_user_id: int = Depends(get_current_user_id),
):
    """Get a conversation and its messages."""
    db = SessionLocal()
    try:
        from models.conversation import Conversation, Message

        conversation = (
            db.query(Conversation)
            .filter(Conversation.id == conversation_id, Conversation.user_id == current_user_id)
            .first()
        )
        if conversation is None:
            return ConversationDetailResponse(success=False, error="对话不存在或无权访问", messages=[])

        messages = (
            db.query(Message)
            .filter(Message.conversation_id == conversation.id)
            .order_by(Message.created_at.asc(), Message.id.asc())
            .all()
        )

        return ConversationDetailResponse(
            success=True,
            conversation=_serialize_conversation(
                conversation,
                message_count=len(messages),
                last_message_preview=((messages[-1].content or "").strip()[:80] if messages else None),
            ),
            messages=[_serialize_message(message) for message in messages],
        )
    except Exception as exc:
        return ConversationDetailResponse(success=False, error=str(exc), messages=[])
    finally:
        db.close()
