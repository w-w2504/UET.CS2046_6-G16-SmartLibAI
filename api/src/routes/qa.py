from fastapi import APIRouter, Request, HTTPException
from src.schemas.qa import QARequest, QAResponse
from src.services.catalog import CatalogError

from src.routes.contract import errors, query_boundary, require_valid_boundary

router = APIRouter(tags=["Evidence-grounded RAG QA"])


@router.post("/qa", response_model=QAResponse, responses=errors(400, 404, 409, 415, 429, 503, 504), dependencies=query_boundary())
async def ask_question(payload: QARequest, request: Request) -> QAResponse:
    """Hỏi đáp có dẫn chứng trong đúng 1 ấn bản (Mục 11 & Mục 12.4)."""
    require_valid_boundary(request)
    from src.services.gemini_adapter import GeminiError
    from src.services.rag_qa import qa_service

    try:
        return await qa_service.answer(
            payload, request.state.request_id, request.client.host if request.client else "unknown",
            request.state.qa_deadline,
        )
    except CatalogError as error:
        raise CatalogError(error.status, error.code, error.message, error.field, module="rag") from None
    except GeminiError as error:
        headers = {"Retry-After": str(error.retry_after)} if error.retry_after is not None else None
        raise HTTPException(
            status_code=error.status_code, headers=headers,
            detail={"code": error.code, "message": str(error), "module": "rag"},
        ) from None

