import asyncio
import os
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, File, HTTPException, Response, UploadFile
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from docpilot.db import (
    User,
    create_user,
    delete_document,
    get_db,
    get_user_by_email,
    init_db,
    list_documents,
    save_document,
)
from docpilot.services.auth_service import (
    InvalidTokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from docpilot.services.embedding_service import get_embedding_provider
from docpilot.services.pdf_service import extract_page_chunks
from docpilot.services.qa_service import answer_question
from docpilot.services.retrieval_service import RetrievalMode, retrieve_chunks


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    if os.getenv("DATABASE_URL"):
        init_db()
    yield


app = FastAPI(lifespan=lifespan)

UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=50)
    document_id: str | None = None
    mode: RetrievalMode = "vector"


class SearchHit(BaseModel):
    chunk_id: int
    document_id: str
    filename: str
    chunk_index: int
    page_number: int
    section: str
    content: str
    score: float


class SearchResponse(BaseModel):
    query: str
    mode: RetrievalMode
    results: list[SearchHit]

class DocumentInfo(BaseModel):
    id: str
    filename: str
    status: str
    chunk_count: int
    created_at: datetime


class AuthRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=6, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if "@" not in normalized or "." not in normalized.split("@", 1)[-1]:
            raise ValueError("Invalid email address")
        return normalized


class UserResponse(BaseModel):
    id: str
    email: str


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


_bearer_scheme = HTTPBearer(auto_error=False)


def require_db() -> Iterator[Session]:
    if not os.getenv("DATABASE_URL"):
        raise HTTPException(
            status_code=503,
            detail="Database persistence is not enabled (DATABASE_URL is not set).",
        )
    yield from get_db()


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    session: Annotated[Session, Depends(require_db)],
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=401,
            detail="Missing authorization token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_access_token(credentials.credentials)
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = session.get(User, payload.user_id)
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def _auth_response(user: User) -> AuthResponse:
    token = create_access_token(user.id, user.email)
    return AuthResponse(
        access_token=token,
        user=UserResponse(id=user.id, email=user.email),
    )


@app.post("/auth/register", response_model=AuthResponse, status_code=201)
def register(
    payload: AuthRequest,
    session: Annotated[Session, Depends(require_db)],
) -> AuthResponse:
    if get_user_by_email(session, payload.email) is not None:
        raise HTTPException(status_code=409, detail="Email already registered")
    user = create_user(
        session,
        email=payload.email,
        password_hash=hash_password(payload.password),
    )
    session.commit()
    return _auth_response(user)


@app.post("/auth/login", response_model=AuthResponse)
def login(
    payload: AuthRequest,
    session: Annotated[Session, Depends(require_db)],
) -> AuthResponse:
    user = get_user_by_email(session, payload.email)
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return _auth_response(user)


@app.get("/auth/me", response_model=UserResponse)
def me(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserResponse:
    return UserResponse(id=current_user.id, email=current_user.email)


@app.get("/documents", response_model=list[DocumentInfo])
def get_documents(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(require_db)],
) -> list[DocumentInfo]:
    rows = list_documents(session, user_id=current_user.id)
    return [
        DocumentInfo(
            id=doc.id,
            filename=doc.filename,
            status=doc.status,
            chunk_count=chunk_count,
            created_at=doc.created_at,
        )
        for doc, chunk_count in rows
    ]


@app.delete("/documents/{document_id}", status_code=204)
def remove_document(
    document_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(require_db)],
) -> Response:
    document = delete_document(session, document_id, user_id=current_user.id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    session.commit()

    # Best-effort cleanup of the local PDF file if it sits inside UPLOAD_DIR.
    if document.storage_path:
        path = Path(document.storage_path).resolve()
        if path.is_relative_to(UPLOAD_DIR.resolve()) and path.exists():
            path.unlink(missing_ok=True)

    return Response(status_code=204)

@app.get("/")
def root():
    return {"message": "DocPilot API is running"}


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.post("/upload")
async def upload_pdf(
    file: Annotated[UploadFile, File(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(require_db)],
):
    filename = Path(file.filename or "").name
    if not filename or filename in {".", ".."}:
        raise HTTPException(status_code=400, detail="Invalid filename")

    filepath = UPLOAD_DIR / filename
    if not filepath.resolve().is_relative_to(UPLOAD_DIR.resolve()):
        raise HTTPException(status_code=400, detail="Invalid filename")
    content = await file.read()
    await asyncio.to_thread(filepath.write_bytes, content)

    pages, text, page_chunks = extract_page_chunks(str(filepath))

    provider = get_embedding_provider()
    embeddings = (
        provider.embed_texts([content for _page, content in page_chunks])
        if provider is not None
        else None
    )
    document = save_document(
        session,
        filename=filename,
        storage_path=str(filepath),
        page_chunks=page_chunks,
        embeddings=embeddings,
        user_id=current_user.id,
    )
    session.commit()
    document_id = document.id
    embedded = embeddings is not None

    return {
        "filename": filename,
        "saved_to": str(filepath),
        "pages": pages,
        "chunks": len(page_chunks),
        "preview": text[:500],
        "document_id": document_id,
        "embedded": embedded,
    }


@app.post("/search", response_model=SearchResponse)
def search_documents(
    payload: SearchRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(require_db)],
) -> SearchResponse:
    try:
        hits = retrieve_chunks(
            session,
            payload.query,
            top_k=payload.top_k,
            document_id=payload.document_id,
            user_id=current_user.id,
            mode=payload.mode,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return SearchResponse(
        query=payload.query,
        mode=payload.mode,
        results=[SearchHit(**asdict(hit)) for hit in hits],
    )


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)
    document_id: str | None = None
    mode: RetrievalMode = "vector"


class CitationResponse(BaseModel):
    document_id: str
    filename: str
    page_number: int
    section: str
    label: str


class AskResponse(BaseModel):
    question: str
    answer: str
    citations: list[CitationResponse]
    sources: list[SearchHit]
    grounded: bool
    mode: RetrievalMode


@app.post("/ask", response_model=AskResponse)
def ask_question(
    payload: AskRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(require_db)],
) -> AskResponse:
    try:
        result = answer_question(
            session,
            payload.question,
            top_k=payload.top_k,
            document_id=payload.document_id,
            user_id=current_user.id,
            mode=payload.mode,
        )
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"LLM request failed: {exc}") from exc

    return AskResponse(
        question=result.question,
        answer=result.answer,
        citations=[CitationResponse(**asdict(c)) for c in result.citations],
        sources=[SearchHit(**asdict(hit)) for hit in result.sources],
        grounded=result.grounded,
        mode=result.mode,
    )
