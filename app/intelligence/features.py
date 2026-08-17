"""Feature engineering for org × blood-group × component cells plus donor vectors."""
from __future__ import annotations

import math
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from statistics import mean, pstdev
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.intelligence.feature_catalog import FEATURE_CATALOG
from app.intelligence.geo import haversine_km, travel_minutes
from app.intelligence.holidays import is_holiday
from app.models.blood_requests import BloodRequest, RequestPriority, RequestStatus
from app.models.blood_units import BloodUnit, BloodUnitStatus
from app.models.donations import Donation, DonationStatus
from app.models.donors import Donor
from app.models.intelligence import IntelligenceDailyFact
from app.models.organizations import Organization, OrganizationType
from app.models.reference_tables import BloodComponent, BloodGroup
from app.models.transfers import Transfer, TransferStatus


@dataclass
class CellContext:
    organization_id: uuid.UUID
    organization_name: str
    organization_type: str
    blood_group_id: uuid.UUID
    blood_group_code: str
    blood_component_id: uuid.UUID
    blood_component_code: str
    values: dict[str, float] = field(default_factory=dict)


def _slope(ys: list[float]) -> float:
    n = len(ys)
    if n < 2:
        return 0.0
    xs = list(range(n))
    xbar = (n - 1) / 2.0
    ybar = mean(ys)
    num = sum((x - xbar) * (y - ybar) for x, y in zip(xs, ys))
    den = sum((x - xbar) ** 2 for x in xs) or 1.0
    return num / den


def _rolling(vals: list[float], window: int) -> float:
    if not vals:
        return 0.0
    chunk = vals[-window:]
    return mean(chunk) if chunk else 0.0


async def load_reference_maps(db: AsyncSession) -> tuple[dict, dict]:
    groups = (await db.execute(select(BloodGroup))).scalars().all()
    comps = (await db.execute(select(BloodComponent))).scalars().all()
    return {g.id: g.code for g in groups}, {c.id: c.code for c in comps}


async def build_cell_features(
    db: AsyncSession,
    organization_id: Optional[uuid.UUID] = None,
    lookback_days: int = 90,
) -> list[CellContext]:
    today = date.today()
    start = today.fromordinal(today.toordinal() - lookback_days)

    org_q = select(Organization).options(
        selectinload(Organization.hospital),
        selectinload(Organization.blood_bank),
    )
    if organization_id:
        org_q = org_q.where(Organization.id == organization_id)
    orgs = (await db.execute(org_q)).scalars().all()
    if not orgs:
        return []

    org_ids = [o.id for o in orgs]
    org_by_id = {o.id: o for o in orgs}
    group_map, comp_map = await load_reference_maps(db)

    facts = (
        await db.execute(
            select(IntelligenceDailyFact).where(
                IntelligenceDailyFact.organization_id.in_(org_ids),
                IntelligenceDailyFact.fact_date >= start,
                IntelligenceDailyFact.fact_date <= today,
            )
        )
    ).scalars().all()

    series: dict[tuple, list[IntelligenceDailyFact]] = defaultdict(list)
    for f in facts:
        series[(f.organization_id, f.blood_group_id, f.blood_component_id)].append(f)
    for key in series:
        series[key].sort(key=lambda x: x.fact_date)

    units = (
        await db.execute(
            select(BloodUnit).where(BloodUnit.organization_id.in_(org_ids))
        )
    ).scalars().all()

    now = datetime.now(timezone.utc)
    inv: dict[tuple, dict] = defaultdict(lambda: {
        "available": 0, "reserved": 0, "quarantined": 0, "dispatched": 0,
        "rbc": 0, "plt": 0, "plasma": 0, "cryo": 0,
        "exp0": 0, "exp1": 0, "exp3": 0, "exp7": 0,
        "ages": [], "volume_ml": 0,
    })
    for u in units:
        key = (u.organization_id, u.blood_group_id, u.blood_component_id)
        rec = inv[key]
        rec["volume_ml"] += u.volume_ml or 0
        code = comp_map.get(u.blood_component_id, "")
        if u.status == BloodUnitStatus.AVAILABLE:
            rec["available"] += 1
            if code == "PACKED_RBC":
                rec["rbc"] += 1
            elif code == "PLATELETS":
                rec["plt"] += 1
            elif code == "PLASMA":
                rec["plasma"] += 1
            elif code == "CRYOPRECIPITATE":
                rec["cryo"] += 1
            exp = u.expiry_date
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            days = (exp - now).days
            rec["ages"].append(max(0, (now - (u.collection_date.replace(tzinfo=timezone.utc) if u.collection_date.tzinfo is None else u.collection_date)).days))
            if days <= 0:
                rec["exp0"] += 1
            if days <= 1:
                rec["exp1"] += 1
            if days <= 3:
                rec["exp3"] += 1
            if days <= 7:
                rec["exp7"] += 1
        elif u.status == BloodUnitStatus.RESERVED:
            rec["reserved"] += 1
        elif u.status == BloodUnitStatus.UNDER_TESTING:
            rec["quarantined"] += 1
        elif u.status == BloodUnitStatus.TRANSFERRED:
            rec["dispatched"] += 1

    pending = (
        await db.execute(
            select(BloodRequest).where(
                BloodRequest.requesting_organization_id.in_(org_ids),
                BloodRequest.status.in_([RequestStatus.PENDING, RequestStatus.APPROVED, RequestStatus.PARTIALLY_FULFILLED]),
            )
        )
    ).scalars().all()
    pending_by_cell: dict[tuple, list[BloodRequest]] = defaultdict(list)
    for r in pending:
        pending_by_cell[(r.requesting_organization_id, r.blood_group_id, r.blood_component_id)].append(r)

    cancelled_q = (
        select(
            BloodRequest.requesting_organization_id,
            func.count(BloodRequest.id),
        )
        .where(
            BloodRequest.requesting_organization_id.in_(org_ids),
            BloodRequest.status == RequestStatus.CANCELLED,
        )
        .group_by(BloodRequest.requesting_organization_id)
    )
    cancelled_by_org = {row[0]: int(row[1]) for row in (await db.execute(cancelled_q)).all()}

    transfers = (
        await db.execute(
            select(Transfer).where(
                Transfer.sender_organization_id.in_(org_ids) | Transfer.receiver_organization_id.in_(org_ids)
            )
        )
    ).scalars().all()
    delivery_mins: list[float] = []
    received = dispatched = cancelled_tx = 0
    for t in transfers:
        if t.status == TransferStatus.RECEIVED:
            received += 1
            if t.dispatched_at and t.received_at:
                delivery_mins.append((t.received_at - t.dispatched_at).total_seconds() / 60.0)
        elif t.status == TransferStatus.DISPATCHED:
            dispatched += 1
        elif t.status == TransferStatus.CANCELLED:
            cancelled_tx += 1
    avg_delivery = mean(delivery_mins) if delivery_mins else 30.0
    delivery_success = received / max(received + cancelled_tx, 1)

    banks = [o for o in orgs if o.organization_type == OrganizationType.BLOOD_BANK]
    hospitals = [o for o in orgs if o.organization_type == OrganizationType.HOSPITAL]
    # Nearby counts should consider all orgs with coords, not only scoped list when scoped to one org.
    all_orgs = orgs
    if organization_id:
        all_orgs = (await db.execute(select(Organization))).scalars().all()
        banks = [o for o in all_orgs if o.organization_type == OrganizationType.BLOOD_BANK]
        hospitals = [o for o in all_orgs if o.organization_type == OrganizationType.HOSPITAL]

    available_by_org_cell: dict[tuple, int] = defaultdict(int)
    for (oid, gid, cid), rec in inv.items():
        available_by_org_cell[(oid, gid, cid)] = rec["available"]

    cells: list[CellContext] = []
    keys = set(series.keys()) | set(inv.keys()) | set(pending_by_cell.keys())
    if not keys:
        # Still emit a cell per org × common product if we have orgs but no activity.
        gid = next(iter(group_map))
        cid = next(iter(comp_map))
        keys = {(o.id, gid, cid) for o in orgs}

    holiday_today = is_holiday(today)

    for org_id, gid, cid in keys:
        org = org_by_id.get(org_id)
        if org is None:
            continue
        rows = series.get((org_id, gid, cid), [])
        demands = [float(r.demand_units) for r in rows]
        available_hist = [float(r.available_units) for r in rows]
        expired_hist = [float(r.expired_units) for r in rows]
        discarded_hist = [float(r.discarded_units) for r in rows]
        issued_hist = [float(r.issued_units) for r in rows]
        emerg_hist = [float(r.emergency_request_count) for r in rows]
        req_hist = [float(r.request_count) for r in rows]
        avg_u_hist = [float(r.avg_units_per_request) for r in rows]
        donations_hist = [float(r.donations_units) for r in rows]

        weekend_vals = [float(r.demand_units) for r in rows if r.fact_date.weekday() >= 5]
        holiday_vals = [float(r.demand_units) for r in rows if is_holiday(r.fact_date)]
        month_vals = [float(r.demand_units) for r in rows if r.fact_date.month == today.month]

        rec = inv[(org_id, gid, cid)]
        ma7 = _rolling(demands, 7)
        ma30 = _rolling(demands, 30)
        ma90 = _rolling(demands, 90)
        vol = pstdev(demands[-30:]) if len(demands[-30:]) > 1 else 0.0
        avg_inv = mean(available_hist[-30:]) if available_hist[-30:] else float(rec["available"])
        issued_30 = sum(issued_hist[-30:])
        expired_90 = sum(expired_hist)
        discarded_90 = sum(discarded_hist)
        issued_90 = sum(issued_hist) or 1.0
        stockout_days = sum(1 for a in available_hist if a <= 0)
        safety = max(2.0, 0.3 * ma7)
        near_so = sum(1 for a in available_hist if a < safety)
        n_days = max(len(available_hist), 1)
        growth = (ma7 - ma30) / max(ma30, 1.0)
        days_supply = rec["available"] / max(ma7, 0.1)

        nearby_banks = 0
        nearby_hosp = 0
        regional_inv = 0.0
        regional_demand = 0.0
        for other in all_orgs:
            if other.id == org_id:
                continue
            dist = haversine_km(org.latitude, org.longitude, other.latitude, other.longitude)
            if dist <= 50:
                if other.organization_type == OrganizationType.BLOOD_BANK:
                    nearby_banks += 1
                elif other.organization_type == OrganizationType.HOSPITAL:
                    nearby_hosp += 1
                regional_inv += available_by_org_cell.get((other.id, gid, cid), 0)
        # regional demand from facts of nearby orgs
        for (oid2, gid2, cid2), frows in series.items():
            if gid2 != gid or cid2 != cid:
                continue
            other = next((o for o in all_orgs if o.id == oid2), None)
            if other is None or oid2 == org_id:
                continue
            dist = haversine_km(org.latitude, org.longitude, other.latitude, other.longitude)
            if dist <= 50:
                regional_demand += _rolling([float(r.demand_units) for r in frows], 7)

        pending_reqs = pending_by_cell.get((org_id, gid, cid), [])
        requested_qty = sum(r.units_requested for r in pending_reqs)
        sev = 0
        hours_until = 72.0
        prio_map = {RequestPriority.LOW: 1, RequestPriority.MEDIUM: 2, RequestPriority.HIGH: 3, RequestPriority.URGENT: 4}
        for r in pending_reqs:
            sev = max(sev, prio_map.get(r.priority, 0))
            rb = r.required_by
            if rb.tzinfo is None:
                rb = rb.replace(tzinfo=timezone.utc)
            hours_until = min(hours_until, (rb - now).total_seconds() / 3600.0)

        nearest_dist = 999.0
        compatible_nearby = 0
        nearest_travel = 60.0
        for other in all_orgs:
            stock = available_by_org_cell.get((other.id, gid, cid), 0)
            if other.id == org_id or stock <= 0:
                continue
            dist = haversine_km(org.latitude, org.longitude, other.latitude, other.longitude)
            compatible_nearby += stock
            if dist < nearest_dist:
                nearest_dist = dist
                nearest_travel = travel_minutes(dist, today, holiday_today)

        hosp = org.hospital
        bank = org.blood_bank
        beds = float(hosp.beds_count or 0) if hosp else 0.0
        icu = 1.0 if hosp and hosp.has_icu else 0.0
        trauma = 1.0 if hosp and hosp.has_trauma else 0.0
        surgical = float(hosp.surgical_volume_monthly or 0) if hosp else 0.0
        capacity_l = float(bank.storage_capacity_liters or 0) if bank else 0.0
        util = (rec["volume_ml"] / 1000.0) / max(capacity_l, 1.0) if capacity_l else 0.0

        all_avail = [available_by_org_cell.get((o.id, gid, cid), 0) for o in all_orgs]
        imbalance = (pstdev(all_avail) / mean(all_avail)) if len(all_avail) > 1 and mean(all_avail) > 0 else 0.0

        gcode = group_map.get(gid, "")
        rh = 1.0 if gcode.endswith("POS") else 0.0
        predicted_placeholder = max(ma7 * 7, 0.1)
        sdr = rec["available"] / predicted_placeholder

        values = {spec.code: 0.0 for spec in FEATURE_CATALOG}
        values.update({
            "demand_daily": demands[-1] if demands else 0.0,
            "demand_weekly": sum(demands[-7:]),
            "demand_monthly": sum(demands[-30:]),
            "demand_trend": _slope(demands[-30:] or [0.0]),
            "demand_ma_7": ma7,
            "demand_ma_30": ma30,
            "demand_ma_90": ma90,
            "demand_volatility": vol,
            "demand_peak": max(demands) if demands else 0.0,
            "demand_min": min(demands) if demands else 0.0,
            "emergency_requests_avg": mean(emerg_hist[-30:]) if emerg_hist[-30:] else 0.0,
            "emergency_request_frequency": (sum(emerg_hist[-30:]) / max(sum(req_hist[-30:]), 1)),
            "avg_units_per_request": mean(avg_u_hist[-30:]) if avg_u_hist[-30:] else 0.0,
            "demand_by_blood_group": sum(demands[-30:]),
            "demand_by_component": sum(demands[-30:]),
            "demand_by_department": 0.0,
            "weekend_demand": mean(weekend_vals) if weekend_vals else ma7,
            "holiday_demand": mean(holiday_vals) if holiday_vals else ma7,
            "seasonal_demand": mean(month_vals) if month_vals else ma30,
            "demand_growth_rate": growth,
            "inv_rbc": float(rec["rbc"]),
            "inv_platelets": float(rec["plt"]),
            "inv_plasma": float(rec["plasma"]),
            "inv_cryo": float(rec["cryo"]),
            "inv_by_abo": float(rec["available"]),
            "inv_by_rh": rh,
            "available_units": float(rec["available"]),
            "reserved_units": float(rec["reserved"]),
            "quarantined_units": float(rec["quarantined"]),
            "dispatched_units": float(rec["dispatched"]),
            "avg_inventory": avg_inv,
            "min_inventory": min(available_hist) if available_hist else float(rec["available"]),
            "max_inventory": max(available_hist) if available_hist else float(rec["available"]),
            "safety_stock": safety,
            "days_of_supply": days_supply,
            "inventory_turnover": issued_30 / max(avg_inv, 1.0),
            "inventory_growth": (rec["available"] - avg_inv) / max(avg_inv, 1.0),
            "stockout_frequency": stockout_days / n_days,
            "near_stockout_frequency": near_so / n_days,
            "inventory_imbalance": imbalance,
            "expiring_today": float(rec["exp0"]),
            "expiring_24h": float(rec["exp1"]),
            "expiring_3d": float(rec["exp3"]),
            "expiring_7d": float(rec["exp7"]),
            "historical_expiry_rate": expired_90 / max(expired_90 + issued_90, 1.0),
            "component_wastage_rate": (expired_90 + discarded_90) / max(expired_90 + discarded_90 + issued_90, 1.0),
            "group_wastage_rate": (expired_90 + discarded_90) / max(expired_90 + discarded_90 + issued_90, 1.0),
            "hospital_wastage_rate": (expired_90 + discarded_90) / max(expired_90 + discarded_90 + issued_90, 1.0),
            "avg_inventory_age": mean(rec["ages"]) if rec["ages"] else 0.0,
            "oldest_unit_age": max(rec["ages"]) if rec["ages"] else 0.0,
            "avg_storage_duration": mean(rec["ages"]) if rec["ages"] else 0.0,
            "discard_frequency": mean(discarded_hist[-30:]) if discarded_hist[-30:] else 0.0,
            "historical_wastage_value": expired_90 + discarded_90,
            "predicted_wastage": 0.0,
            "redistribution_opportunity": float(rec["exp7"]),
            "hospital_lat": float(org.latitude or 0),
            "hospital_lon": float(org.longitude or 0),
            "hospital_type": 1.0 if org.organization_type == OrganizationType.HOSPITAL else 0.0,
            "bed_capacity": beds,
            "icu_capacity": icu,
            "trauma_capacity": trauma,
            "surgical_volume": surgical,
            "avg_blood_consumption": ma30,
            "hospital_emergency_demand": mean(emerg_hist[-30:]) if emerg_hist[-30:] else 0.0,
            "group_consumption_profile": sum(demands[-30:]),
            "component_consumption_profile": sum(demands[-30:]),
            "avg_request_size": mean(avg_u_hist[-30:]) if avg_u_hist[-30:] else 0.0,
            "request_frequency": sum(req_hist[-30:]),
            "fulfilment_time_hours": avg_delivery / 60.0,
            "historical_shortages": stockout_days / n_days,
            "historical_cancellations": float(cancelled_by_org.get(org_id, 0)),
            "distance_bank_hospital": nearest_dist if nearest_dist < 999 else 0.0,
            "travel_time_min": nearest_travel,
            "avg_delivery_time_min": avg_delivery,
            "traffic_proxy": 1.2 if today.weekday() >= 5 or holiday_today else 1.0,
            "road_accessibility": 1.0,
            "nearby_blood_banks": float(nearby_banks),
            "nearby_hospitals": float(nearby_hosp),
            "regional_inventory": regional_inv,
            "regional_demand": regional_demand,
            "regional_shortage_frequency": 0.0,
            "donor_density": 0.0,
            "population_density_proxy": beds,
            "historical_emergencies_region": sum(emerg_hist),
            "regional_demand_growth": growth,
            "regional_supply_growth": _slope(donations_hist[-30:] or [0.0]),
            "emergency_freq": (sum(emerg_hist[-30:]) / max(sum(req_hist[-30:]), 1)),
            "current_severity": float(sev),
            "requested_quantity": float(requested_qty),
            "current_available_qty": float(rec["available"]),
            "predicted_demand_horizon": predicted_placeholder,
            "hours_until_required": max(0.0, hours_until),
            "nearby_source_count": float(nearby_banks),
            "distance_nearest_source": nearest_dist if nearest_dist < 999 else 0.0,
            "compatible_inventory_nearby": float(compatible_nearby),
            "transport_availability": 0.8,
            "current_regional_shortage": max(0.0, regional_demand - regional_inv),
            "simultaneous_requests": float(len(pending_reqs)),
            "historical_emergency_demand": sum(emerg_hist),
            "surge_probability": 0.0,
            "emergency_fulfilment_probability": 0.0,
            "tx_distance_km": nearest_dist if nearest_dist < 999 else 0.0,
            "tx_travel_time_min": nearest_travel,
            "vehicle_availability": 1.0,
            "driver_availability": 1.0,
            "dispatch_delay_min": 15.0,
            "historical_delivery_reliability": delivery_success,
            "route_reliability": delivery_success,
            "current_traffic_multiplier": 1.2 if today.weekday() >= 5 else 1.0,
            "delivery_success_rate": delivery_success,
            "avg_transport_duration_min": avg_delivery,
            "temperature_alert": 0.0,
            "storage_alerts": 1.0 if util > 0.9 else 0.0,
            "refrigerator_availability": 1.0,
            "equipment_failures": 0.0,
            "power_interruptions": 0.0,
            "backup_power": 1.0,
            "storage_capacity": capacity_l,
            "storage_utilization": util,
            "testing_tat_hours": 12.0,
            "processing_tat_hours": 24.0,
            "staff_availability": 1.0,
            "collection_center_capacity": capacity_l,
            "laboratory_workload": float(rec["quarantined"]),
            "transport_capacity": 1.0,
            "operational_downtime": 0.0,
            "req_quantity": float(requested_qty),
            "req_required_by_hours": max(0.0, hours_until),
            "req_is_emergency": 1.0 if sev >= 3 else 0.0,
            "req_queue_length": float(len(pending_reqs)),
            "req_fulfilment_deadline_hours": max(0.0, hours_until),
            "supply_demand_ratio": sdr,
            "shortage_probability": 0.0,
            "wastage_probability": 0.0,
            "fulfilment_probability": 0.0,
            "emergency_risk": 0.0,
            "network_health_score": 0.0,
        })

        cells.append(
            CellContext(
                organization_id=org_id,
                organization_name=org.name,
                organization_type=org.organization_type.value,
                blood_group_id=gid,
                blood_group_code=gcode,
                blood_component_id=cid,
                blood_component_code=comp_map.get(cid, ""),
                values=values,
            )
        )
    return cells


def model_vector(values: dict) -> list[float]:
    return [float(values.get(k, 0.0) or 0.0) for k in MODEL_FEATURE_KEYS]


async def build_donor_features(
    db: AsyncSession,
    blood_group_id: Optional[uuid.UUID] = None,
    center_lat: Optional[float] = None,
    center_lon: Optional[float] = None,
) -> list[dict]:
    q = select(Donor).options(selectinload(Donor.donations), selectinload(Donor.blood_group))
    if blood_group_id:
        q = q.where(Donor.blood_group_id == blood_group_id)
    donors = (await db.execute(q)).scalars().all()
    today = date.today()
    out = []
    for d in donors:
        donations = d.donations or []
        n = len(donations)
        attended = sum(1 for x in donations if x.status in {DonationStatus.COLLECTION, DonationStatus.TESTING, DonationStatus.APPROVED})
        cancelled = sum(1 for x in donations if x.status == DonationStatus.REJECTED)
        last = d.last_donation_date
        last_days = (today - last).days if last else 400
        dist = haversine_km(d.latitude, d.longitude, center_lat, center_lon)
        values = {
            "donation_history_count": float(n),
            "last_donation_days": float(last_days),
            "donation_frequency": float(n) / max(last_days / 365.0, 0.25),
            "historical_response_rate": attended / max(n, 1),
            "appointment_attendance_rate": attended / max(n, 1),
            "cancellation_rate": cancelled / max(n, 1),
            "distance_to_center": dist if dist < 999 else 15.0,
            "inactivity_days": float(last_days),
            "emergency_response_history": 0.0,
        }
        out.append({
            "donor_id": str(d.id),
            "full_name": d.full_name,
            "is_eligible": bool(d.is_eligible),
            "blood_group_id": str(d.blood_group_id),
            "blood_group_code": d.blood_group.code if d.blood_group else None,
            "values": values,
        })
    return out
