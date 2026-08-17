"""Rebuild intelligence_daily_facts from operational tables."""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import Date, Integer, cast, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.blood_requests import BloodRequest, RequestPriority
from app.models.blood_units import BloodUnit, BloodUnitStatus
from app.models.intelligence import IntelligenceDailyFact


FactKey = tuple[date, uuid.UUID, uuid.UUID, uuid.UUID]


def _empty() -> dict:
    return {
        "demand_units": 0,
        "emergency_request_count": 0,
        "request_count": 0,
        "avg_units_per_request": 0.0,
        "donations_units": 0,
        "issued_units": 0,
        "expired_units": 0,
        "discarded_units": 0,
        "available_units": 0,
        "reserved_units": 0,
        "quarantined_units": 0,
        "dispatched_units": 0,
    }


async def rebuild_facts(
    db: AsyncSession,
    start_date: date,
    end_date: date,
    organization_id: Optional[uuid.UUID] = None,
) -> int:
    """Replace facts in [start_date, end_date] from live operational data."""
    bucket: dict[FactKey, dict] = defaultdict(_empty)

    org_filter_req = []
    org_filter_unit = []
    if organization_id:
        org_filter_req.append(BloodRequest.requesting_organization_id == organization_id)
        org_filter_unit.append(BloodUnit.organization_id == organization_id)

    start_dt = datetime.combine(start_date, datetime.min.time(), tzinfo=timezone.utc)
    end_dt = datetime.combine(end_date + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)

    req_date = cast(BloodRequest.created_at, Date)
    req_q = (
        select(
            req_date.label("d"),
            BloodRequest.requesting_organization_id,
            BloodRequest.blood_group_id,
            BloodRequest.blood_component_id,
            func.coalesce(func.sum(BloodRequest.units_requested), 0),
            func.count(BloodRequest.id),
            func.coalesce(
                func.sum(
                    func.cast(
                        BloodRequest.priority.in_([RequestPriority.HIGH, RequestPriority.URGENT]),
                        Integer,
                    )
                ),
                0,
            ),
            func.coalesce(func.avg(BloodRequest.units_requested), 0.0),
        )
        .where(BloodRequest.created_at >= start_dt, BloodRequest.created_at < end_dt, *org_filter_req)
        .group_by(
            req_date,
            BloodRequest.requesting_organization_id,
            BloodRequest.blood_group_id,
            BloodRequest.blood_component_id,
        )
    )
    for d, org_id, gid, cid, demand, nreq, nemerg, avg_u in (await db.execute(req_q)).all():
        key = (d, org_id, gid, cid)
        bucket[key]["demand_units"] = int(demand or 0)
        bucket[key]["request_count"] = int(nreq or 0)
        bucket[key]["emergency_request_count"] = int(nemerg or 0)
        bucket[key]["avg_units_per_request"] = float(avg_u or 0)

    coll_date = cast(BloodUnit.collection_date, Date)
    coll_q = (
        select(
            coll_date.label("d"),
            BloodUnit.organization_id,
            BloodUnit.blood_group_id,
            BloodUnit.blood_component_id,
            func.count(BloodUnit.id),
        )
        .where(BloodUnit.collection_date >= start_dt, BloodUnit.collection_date < end_dt, *org_filter_unit)
        .group_by(coll_date, BloodUnit.organization_id, BloodUnit.blood_group_id, BloodUnit.blood_component_id)
    )
    for d, org_id, gid, cid, n in (await db.execute(coll_q)).all():
        bucket[(d, org_id, gid, cid)]["donations_units"] = int(n or 0)

    exp_date = cast(BloodUnit.expiry_date, Date)
    exp_q = (
        select(
            exp_date.label("d"),
            BloodUnit.organization_id,
            BloodUnit.blood_group_id,
            BloodUnit.blood_component_id,
            func.count(BloodUnit.id),
        )
        .where(
            BloodUnit.status == BloodUnitStatus.EXPIRED,
            BloodUnit.expiry_date >= start_dt,
            BloodUnit.expiry_date < end_dt,
            *org_filter_unit,
        )
        .group_by(exp_date, BloodUnit.organization_id, BloodUnit.blood_group_id, BloodUnit.blood_component_id)
    )
    for d, org_id, gid, cid, n in (await db.execute(exp_q)).all():
        bucket[(d, org_id, gid, cid)]["expired_units"] = int(n or 0)

    upd_date = cast(BloodUnit.updated_at, Date)
    status_map = {
        BloodUnitStatus.ISSUED: "issued_units",
        BloodUnitStatus.DISCARDED: "discarded_units",
        BloodUnitStatus.TRANSFERRED: "dispatched_units",
    }
    for status, field in status_map.items():
        q = (
            select(
                upd_date.label("d"),
                BloodUnit.organization_id,
                BloodUnit.blood_group_id,
                BloodUnit.blood_component_id,
                func.count(BloodUnit.id),
            )
            .where(
                BloodUnit.status == status,
                BloodUnit.updated_at >= start_dt,
                BloodUnit.updated_at < end_dt,
                *org_filter_unit,
            )
            .group_by(upd_date, BloodUnit.organization_id, BloodUnit.blood_group_id, BloodUnit.blood_component_id)
        )
        for d, org_id, gid, cid, n in (await db.execute(q)).all():
            bucket[(d, org_id, gid, cid)][field] = int(n or 0)

    today = date.today()
    if start_date <= today <= end_date:
        snap_q = (
            select(
                BloodUnit.organization_id,
                BloodUnit.blood_group_id,
                BloodUnit.blood_component_id,
                BloodUnit.status,
                func.count(BloodUnit.id),
            )
            .where(*org_filter_unit)
            .group_by(
                BloodUnit.organization_id,
                BloodUnit.blood_group_id,
                BloodUnit.blood_component_id,
                BloodUnit.status,
            )
        )
        snap_field = {
            BloodUnitStatus.AVAILABLE: "available_units",
            BloodUnitStatus.RESERVED: "reserved_units",
            BloodUnitStatus.UNDER_TESTING: "quarantined_units",
            BloodUnitStatus.TRANSFERRED: "dispatched_units",
        }
        for org_id, gid, cid, status, n in (await db.execute(snap_q)).all():
            field = snap_field.get(status)
            if not field:
                continue
            bucket[(today, org_id, gid, cid)][field] = int(n or 0)

    del_q = delete(IntelligenceDailyFact).where(
        IntelligenceDailyFact.fact_date >= start_date,
        IntelligenceDailyFact.fact_date <= end_date,
    )
    if organization_id:
        del_q = del_q.where(IntelligenceDailyFact.organization_id == organization_id)
    await db.execute(del_q)

    rows = 0
    for (d, org_id, gid, cid), vals in bucket.items():
        db.add(
            IntelligenceDailyFact(
                fact_date=d,
                organization_id=org_id,
                blood_group_id=gid,
                blood_component_id=cid,
                **vals,
            )
        )
        rows += 1
    await db.flush()
    return rows
