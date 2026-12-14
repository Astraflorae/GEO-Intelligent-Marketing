"""History association routes. Section 3 fills endpoints; prefix is fixed."""

from fastapi import APIRouter

router = APIRouter(tags=["history"])


@router.get("/history/health")
def history_health() -> dict[str, str]:
    return {"status": "stub", "note": "历史关联由独立模块提供。同文探索不计正式统计。"}
