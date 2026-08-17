"""Network redistribution: ML predicts shortage; optimizer recommends transfers.

Hard constraints:
- do not drain a source below safety stock
- prefer FEFO (units near expiry) and sufficient surplus over mere proximity
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from app.intelligence.geo import haversine_km, travel_minutes
from app.intelligence.holidays import is_holiday
from datetime import date


@dataclass
class TransferRecommendation:
    from_organization_id: uuid.UUID
    from_organization_name: str
    to_organization_id: uuid.UUID
    to_organization_name: str
    blood_group_code: str
    blood_component_code: str
    units: int
    distance_km: float
    travel_time_min: float
    reason: str


def _greedy(
    sites: list[dict],
    distance_fn,
) -> list[TransferRecommendation]:
    recs: list[TransferRecommendation] = []
    surplus = []
    deficit = []
    for s in sites:
        free = int(s["available"] - s["safety_stock"] - max(s["predicted_demand_7d"] * 0.3, 0))
        need = int(max(0, s["predicted_demand_7d"] - s["available"] + s["pending_requested"]))
        if free > 0:
            surplus.append({**s, "free": free})
        if need > 0:
            deficit.append({**s, "need": need})

    # FEFO: ship from sites with highest expiring_7d first among surplus.
    surplus.sort(key=lambda x: (-x["expiring_7d"], -x["free"]))
    deficit.sort(key=lambda x: -x["need"])

    for dest in deficit:
        remaining = dest["need"]
        ranked = []
        for src in surplus:
            if src["organization_id"] == dest["organization_id"] or src["free"] <= 0:
                continue
            if src["blood_group_code"] != dest["blood_group_code"]:
                continue
            if src["blood_component_code"] != dest["blood_component_code"]:
                continue
            dist, mins = distance_fn(src, dest)
            # Score: inventory surplus and expiry outweigh raw distance.
            score = src["free"] * 2.0 + src["expiring_7d"] * 3.0 - mins * 0.05
            ranked.append((score, src, dist, mins))
        ranked.sort(key=lambda x: -x[0])
        for score, src, dist, mins in ranked:
            if remaining <= 0:
                break
            qty = min(src["free"], remaining)
            if qty <= 0:
                continue
            src["free"] -= qty
            remaining -= qty
            recs.append(
                TransferRecommendation(
                    from_organization_id=src["organization_id"],
                    from_organization_name=src["organization_name"],
                    to_organization_id=dest["organization_id"],
                    to_organization_name=dest["organization_name"],
                    blood_group_code=src["blood_group_code"],
                    blood_component_code=src["blood_component_code"],
                    units=qty,
                    distance_km=round(dist, 2),
                    travel_time_min=round(mins, 1),
                    reason=(
                        f"Surplus {src['free'] + qty} with {int(src['expiring_7d'])} units near expiry; "
                        f"ETA {round(mins)} min"
                    ),
                )
            )
    return recs


def optimize_transfers(sites: list[dict], org_coords: dict[uuid.UUID, tuple]) -> list[TransferRecommendation]:
    """sites items need: organization_id, organization_name, blood_group_code,
    blood_component_code, available, safety_stock, predicted_demand_7d,
    pending_requested, expiring_7d.
    """
    today = date.today()
    holiday = is_holiday(today)

    def distance_fn(src, dest):
        c1 = org_coords.get(src["organization_id"], (None, None))
        c2 = org_coords.get(dest["organization_id"], (None, None))
        dist = haversine_km(c1[0], c1[1], c2[0], c2[1])
        return dist, travel_minutes(dist, today, holiday)

    try:
        import pulp
    except ImportError:
        return _greedy(sites, distance_fn)

    recs: list[TransferRecommendation] = []
    # Solve independently per product to keep the MIP small.
    products = {}
    for s in sites:
        products.setdefault((s["blood_group_code"], s["blood_component_code"]), []).append(s)

    for (gcode, ccode), group in products.items():
        surplus_nodes = []
        deficit_nodes = []
        for s in group:
            free = int(s["available"] - s["safety_stock"] - max(s["predicted_demand_7d"] * 0.3, 0))
            need = int(max(0, math_ceil(s["predicted_demand_7d"] - s["available"] + s["pending_requested"])))
            if free > 0:
                surplus_nodes.append({**s, "free": free})
            if need > 0:
                deficit_nodes.append({**s, "need": need})
        if not surplus_nodes or not deficit_nodes:
            continue

        prob = pulp.LpProblem(f"blood_redist_{gcode}_{ccode}", pulp.LpMinimize)
        x = {}
        cost = []
        for i, src in enumerate(surplus_nodes):
            for j, dest in enumerate(deficit_nodes):
                if src["organization_id"] == dest["organization_id"]:
                    continue
                dist, mins = distance_fn(src, dest)
                var = pulp.LpVariable(f"x_{i}_{j}", lowBound=0, cat="Integer")
                x[(i, j)] = (var, dist, mins)
                # Minimize travel, but reward moving expiring stock (negative cost).
                unit_cost = mins - 4.0 * src["expiring_7d"] / max(src["available"], 1)
                cost.append(unit_cost * var)
        if not x:
            continue
        uncovered = []
        for j, dest in enumerate(deficit_nodes):
            u = pulp.LpVariable(f"u_{j}", lowBound=0)
            uncovered.append(u)
            shipped = pulp.lpSum(x[k][0] for k in x if k[1] == j)
            prob += shipped + u == dest["need"]
        for i, src in enumerate(surplus_nodes):
            prob += pulp.lpSum(x[k][0] for k in x if k[0] == i) <= src["free"]
        prob += pulp.lpSum(cost) + 1000 * pulp.lpSum(uncovered)

        try:
            status = prob.solve(pulp.PULP_CBC_CMD(msg=False, timeLimit=5))
        except Exception:
            recs.extend(_greedy(group, distance_fn))
            continue
        if pulp.LpStatus[status] != "Optimal":
            recs.extend(_greedy(group, distance_fn))
            continue
        for (i, j), (var, dist, mins) in x.items():
            qty = int(round(pulp.value(var) or 0))
            if qty <= 0:
                continue
            src = surplus_nodes[i]
            dest = deficit_nodes[j]
            recs.append(
                TransferRecommendation(
                    from_organization_id=src["organization_id"],
                    from_organization_name=src["organization_name"],
                    to_organization_id=dest["organization_id"],
                    to_organization_name=dest["organization_name"],
                    blood_group_code=gcode,
                    blood_component_code=ccode,
                    units=qty,
                    distance_km=round(dist, 2),
                    travel_time_min=round(mins, 1),
                    reason=(
                        f"Optimized source: inventory {int(src['available'])}, "
                        f"{int(src['expiring_7d'])} near expiry, ETA {round(mins)} min"
                    ),
                )
            )
    return recs or _greedy(sites, distance_fn)


def math_ceil(x: float) -> int:
    import math

    return int(math.ceil(max(0.0, x)))
