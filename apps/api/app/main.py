from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from app.http_errors import chinese_validation_error
from sqlalchemy import update

from app.db import SessionLocal
from app.diagnosis.routes import router as diagnosis_router
from app.knowledge.routes import router as knowledge_router
from app.merchants import router as merchants_router
from app.retrieval.routes import router as retrieval_router
from app.models import CrawlJob, DiagnosisReport, MonitorBatch, MonitorRun
from app.monitoring import router as monitoring_router
from app.monitor.history_routes import router as history_router
from app.qa.routes import router as qa_router
from app.degeo.routes import router as degeo_router
from app.research.cases import router as case_router
from app.research.review import router as review_router
from app.monitor.claims import router as claims_router
from app.monitor.paired import router as paired_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    with SessionLocal() as db:
        db.execute(
            update(DiagnosisReport)
            .where(DiagnosisReport.status == "running")
            .values(status="failed", error_message="诊断在服务重启时中断。", current_step="诊断中断")
        )
        db.execute(
            update(CrawlJob)
            .where(CrawlJob.status == "running")
            .values(status="failed", error_message="采集在服务重启时中断。已保存中断前的页面，没有补写缺失内容。", current_step="采集中断")
        )
        db.execute(
            update(MonitorRun)
            .where(MonitorRun.status.in_(("queued", "running")))
            .values(status="failed", error_message="监测在服务重启时中断。没有编造结果。")
        )
        db.execute(
            update(MonitorBatch)
            .where(MonitorBatch.status.in_(("queued", "running")))
            .values(status="failed", error_message="监测在服务重启时中断。没有编造结果。", current_step="监测中断")
        )
        db.commit()
    yield


app = FastAPI(title="见引 GEO", lifespan=lifespan)
app.add_exception_handler(RequestValidationError, chinese_validation_error)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["*"],
)
app.include_router(merchants_router, prefix="/api")
app.include_router(monitoring_router, prefix="/api")
app.include_router(history_router, prefix="/api")
app.include_router(diagnosis_router, prefix="/api")
app.include_router(knowledge_router, prefix="/api")
app.include_router(retrieval_router, prefix="/api")
app.include_router(qa_router, prefix="/api")
app.include_router(degeo_router, prefix="/api")
app.include_router(case_router, prefix="/api")
app.include_router(review_router, prefix="/api")
app.include_router(claims_router, prefix="/api")
app.include_router(paired_router, prefix="/api")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
