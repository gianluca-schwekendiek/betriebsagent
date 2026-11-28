"""Mock ERP: articles and purchase orders."""

from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload

from mock_systems.deps import SessionsDep, found
from mock_systems.models import ErpArticle, ErpPurchaseOrder
from mock_systems.schemas import ArticleOut, Page, PurchaseOrderOut

router = APIRouter(prefix="/erp", tags=["erp"])


@router.get("/articles")
async def search_articles(
    sessions: SessionsDep,
    q: Annotated[str, Query(max_length=100)] = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
) -> Page[ArticleOut]:
    stmt = select(ErpArticle).order_by(ErpArticle.sku).limit(limit)
    if q:
        stmt = stmt.where(
            or_(
                ErpArticle.title.icontains(q, autoescape=True),
                ErpArticle.sku.icontains(q, autoescape=True),
            )
        )
    async with sessions.begin() as session:
        rows = (await session.scalars(stmt)).all()
        return Page(items=[ArticleOut.model_validate(row) for row in rows])


@router.get("/articles/{sku}")
async def get_article(sku: str, sessions: SessionsDep) -> ArticleOut:
    async with sessions.begin() as session:
        row = found(await session.get(ErpArticle, sku), "article")
        return ArticleOut.model_validate(row)


@router.get("/purchase-orders/{po_number}")
async def get_purchase_order(po_number: str, sessions: SessionsDep) -> PurchaseOrderOut:
    async with sessions.begin() as session:
        row = found(
            await session.get(
                ErpPurchaseOrder, po_number, options=[selectinload(ErpPurchaseOrder.lines)]
            ),
            "purchase order",
        )
        return PurchaseOrderOut.model_validate(row)
