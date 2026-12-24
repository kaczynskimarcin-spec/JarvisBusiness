"""Authenticated commerce preparation and owner-controlled manual actions."""

import uuid

from fastapi import APIRouter, Depends, Header, Response
from sqlalchemy import func, select

from app.commerce_adapters import catalog
from app.commerce_contracts import (
    CommerceCoordination,
    ManualSpendReconciliation,
    OfferCreate,
    PublicationReceipt,
    PublicationRequest,
    SalesImport,
)
from app.commerce_coordination import review_view, start_coordination
from app.commerce_engine import (
    create_offer,
    export_package,
    get_offer,
    record_publication,
    request_publication,
)
from app.commerce_results import analyze_results, import_sales, sales_metrics
from app.errors import DomainError
from app.models import CommerceOffer, CommercePublication
from app.research import source_view


def get_publication(session, publication_id, *, lock=False):
    query = select(CommercePublication).where(CommercePublication.id == publication_id)
    row = session.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise DomainError("commerce_publication_not_found", 404)
    return row


def publication_view(row):
    return {
        "id": str(row.id),
        "offer_id": str(row.offer_id),
        "status": row.status,
        "approval_id": str(row.approval_id),
        "intent": row.intent,
        "receipt": row.receipt,
        "platform_verified": False,
    }


def router(factory, settings, owner):
    api = APIRouter(prefix="/commerce")
    owner_only = [Depends(owner)]

    @api.get("/platforms")
    def platforms():
        with factory() as session:
            return catalog(session.scalar(select(func.now())))

    @api.get("/offers")
    def offers():
        with factory() as session:
            return [
                {
                    "id": str(row.id),
                    "artifact_id": str(row.artifact_id),
                    "version": row.version,
                    "platform": row.platform,
                    "simulation": row.snapshot["simulation"],
                    "created_at": row.created_at,
                }
                for row in session.scalars(
                    select(CommerceOffer).order_by(CommerceOffer.created_at.desc()).limit(100)
                )
            ]

    @api.post("/offers", dependencies=owner_only)
    def create(request: OfferCreate, idempotency_key: str = Header(min_length=8, max_length=128)):
        with factory.begin() as session:
            offer = create_offer(session, request, idempotency_key)
            return {
                "id": str(offer.id),
                "version": offer.version,
                "platform": offer.platform,
                "snapshot": offer.snapshot,
            }

    @api.get("/offers/{offer_id}")
    def detail(offer_id: uuid.UUID):
        with factory() as session:
            offer = get_offer(session, offer_id)
            publications = session.scalars(
                select(CommercePublication)
                .where(
                    CommercePublication.offer_id == offer.id,
                )
                .order_by(CommercePublication.created_at.desc())
            ).all()
            return {
                "id": str(offer.id),
                "version": offer.version,
                "platform": offer.platform,
                "snapshot": offer.snapshot,
                "snapshot_hash": offer.snapshot_hash,
                "reviews": review_view(session, offer),
                "publications": [publication_view(row) for row in publications],
                "results": sales_metrics(session, offer_id=offer.id),
            }

    @api.post("/offers/{offer_id}/coordinate", dependencies=owner_only)
    def coordinate(offer_id: uuid.UUID, request: CommerceCoordination):
        with factory.begin() as session:
            offer = start_coordination(
                session, get_offer(session, offer_id, lock=True), request, settings
            )
            return review_view(session, offer)

    @api.get("/offers/{offer_id}/package")
    def package(offer_id: uuid.UUID):
        with factory() as session:
            content = export_package(session, get_offer(session, offer_id))
            return Response(
                content,
                media_type="application/zip",
                headers={
                    "Content-Disposition": f'attachment; filename="commerce-{offer_id}.zip"',
                },
            )

    @api.post("/offers/{offer_id}/publications", dependencies=owner_only)
    def publication(
        offer_id: uuid.UUID,
        request: PublicationRequest,
        idempotency_key: str = Header(min_length=8, max_length=128),
    ):
        with factory.begin() as session:
            row = request_publication(
                session, get_offer(session, offer_id, lock=True), request, idempotency_key
            )
            session.flush()
            return publication_view(row)

    @api.get("/publications/{publication_id}/package", dependencies=owner_only)
    def approved_package(publication_id: uuid.UUID):
        with factory() as session:
            row = get_publication(session, publication_id)
            content = export_package(session, get_offer(session, row.offer_id), publication=row)
            return Response(
                content,
                media_type="application/zip",
                headers={
                    "Content-Disposition": (
                        f'attachment; filename="approved-commerce-{publication_id}.zip"'
                    ),
                },
            )

    @api.post("/publications/{publication_id}/receipt", dependencies=owner_only)
    def receipt(publication_id: uuid.UUID, request: PublicationReceipt):
        with factory.begin() as session:
            row = record_publication(
                session, get_publication(session, publication_id, lock=True), request
            )
            return publication_view(row)

    @api.post("/sales/import", dependencies=owner_only)
    def sales(request: SalesImport):
        with factory.begin() as session:
            return source_view(import_sales(session, request))

    @api.post("/publications/{publication_id}/reconcile", dependencies=owner_only)
    def reconcile(publication_id: uuid.UUID, request: ManualSpendReconciliation):
        from app.commerce_engine import reconcile_manual_spend

        with factory.begin() as session:
            row = reconcile_manual_spend(
                session, get_publication(session, publication_id, lock=True), request
            )
            return publication_view(row)

    @api.post("/offers/{offer_id}/performance", dependencies=owner_only)
    def performance(offer_id: uuid.UUID, request: CommerceCoordination):
        with factory.begin() as session:
            return analyze_results(
                session, get_offer(session, offer_id, lock=True), request, settings
            )

    return api
