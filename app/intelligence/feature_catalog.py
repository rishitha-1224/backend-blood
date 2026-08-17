"""Formal mapping: database fields → feature → ML model(s) → report section.

The engine consumes these internally. The staff report never dumps this list.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FeatureSpec:
    code: str
    name: str
    group: str
    sources: str
    models: tuple[str, ...]
    report_section: str


def _g(
    group: str,
    items: list[tuple[str, str, str, tuple[str, ...], str]],
) -> list[FeatureSpec]:
    return [
        FeatureSpec(code, name, group, sources, models, report)
        for code, name, sources, models, report in items
    ]


DEMAND = _g("demand", [
    ("demand_daily", "Historical daily demand", "intelligence_daily_facts.demand_units", ("demand", "risk"), "demand_forecast"),
    ("demand_weekly", "Historical weekly demand", "sum(demand_units, 7d)", ("demand",), "demand_forecast"),
    ("demand_monthly", "Historical monthly demand", "sum(demand_units, 30d)", ("demand",), "demand_forecast"),
    ("demand_trend", "Demand trend", "slope of 30d demand", ("demand", "risk"), "shortage"),
    ("demand_ma_7", "7-day moving average", "rolling mean demand 7d", ("demand", "risk", "waste"), "demand_forecast"),
    ("demand_ma_30", "30-day moving average", "rolling mean demand 30d", ("demand",), "demand_forecast"),
    ("demand_ma_90", "90-day moving average", "rolling mean demand 90d", ("demand",), "demand_forecast"),
    ("demand_volatility", "Demand volatility", "stdev demand 30d", ("demand", "risk", "emergency"), "shortage"),
    ("demand_peak", "Peak demand", "max demand 90d", ("demand", "emergency"), "emergency"),
    ("demand_min", "Minimum demand", "min demand 90d", ("demand",), "demand_forecast"),
    ("emergency_requests_avg", "Average emergency requests", "avg emergency_request_count 30d", ("emergency", "risk"), "emergency"),
    ("emergency_request_frequency", "Emergency request frequency", "share of emergency requests 30d", ("emergency", "risk"), "emergency"),
    ("avg_units_per_request", "Average units per request", "intelligence_daily_facts.avg_units_per_request", ("demand", "emergency"), "demand_forecast"),
    ("demand_by_blood_group", "Demand by blood group", "facts grouped by blood_groups.code", ("demand",), "seven_day_forecast"),
    ("demand_by_component", "Demand by component", "facts grouped by blood_components.code", ("demand",), "demand_forecast"),
    ("demand_by_department", "Demand by department", "blood_requests.clinical_reason category", ("demand",), "demand_forecast"),
    ("weekend_demand", "Weekend demand", "mean demand where weekday>=5", ("demand",), "demand_forecast"),
    ("holiday_demand", "Holiday demand", "mean demand on holiday calendar", ("demand",), "demand_forecast"),
    ("seasonal_demand", "Seasonal demand", "month-of-year mean vs overall", ("demand",), "demand_forecast"),
    ("demand_growth_rate", "Demand growth rate", "(ma7 - ma30) / max(ma30,1)", ("demand", "risk"), "shortage"),
])

INVENTORY = _g("inventory", [
    ("inv_rbc", "Current RBC inventory", "blood_units PACKED_RBC AVAILABLE", ("supply", "risk"), "demand_forecast"),
    ("inv_platelets", "Current platelet inventory", "blood_units PLATELETS AVAILABLE", ("supply", "waste"), "wastage"),
    ("inv_plasma", "Current plasma inventory", "blood_units PLASMA AVAILABLE", ("supply",), "demand_forecast"),
    ("inv_cryo", "Current cryoprecipitate inventory", "blood_units CRYOPRECIPITATE AVAILABLE", ("supply",), "demand_forecast"),
    ("inv_by_abo", "Inventory by ABO group", "blood_units.blood_group_id", ("supply",), "seven_day_forecast"),
    ("inv_by_rh", "Inventory by Rh type", "blood_groups.code POS/NEG", ("supply",), "seven_day_forecast"),
    ("available_units", "Available units", "blood_units.status=AVAILABLE", ("supply", "risk", "emergency", "optimizer"), "demand_forecast"),
    ("reserved_units", "Reserved units", "blood_units.status=RESERVED", ("supply",), "demand_forecast"),
    ("quarantined_units", "Quarantined units", "blood_units.status=UNDER_TESTING", ("supply", "operational"), "demand_forecast"),
    ("dispatched_units", "Dispatched units", "blood_units.status=TRANSFERRED", ("supply", "transport"), "transport"),
    ("avg_inventory", "Average inventory", "mean available_units 30d facts", ("supply", "waste"), "wastage"),
    ("min_inventory", "Minimum inventory", "min available_units 30d", ("risk",), "shortage"),
    ("max_inventory", "Maximum inventory", "max available_units 30d", ("supply",), "demand_forecast"),
    ("safety_stock", "Safety-stock level", "max(2, 0.3 * demand_ma_7)", ("optimizer", "risk"), "shortage"),
    ("days_of_supply", "Days of supply", "available / max(demand_ma_7, 0.1)", ("risk", "waste"), "shortage"),
    ("inventory_turnover", "Inventory turnover", "issued_30d / max(avg_inventory,1)", ("waste", "supply"), "wastage"),
    ("inventory_growth", "Inventory growth/decline", "(available - avg_inventory) / max(avg_inventory,1)", ("supply", "risk"), "shortage"),
    ("stockout_frequency", "Stock-out frequency", "share of days available=0 in 90d", ("risk",), "shortage"),
    ("near_stockout_frequency", "Near-stockout frequency", "share of days available < safety_stock", ("risk",), "shortage"),
    ("inventory_imbalance", "Inventory imbalance across locations", "stdev available across orgs / mean", ("optimizer", "network"), "redistribution"),
])

EXPIRY = _g("expiry", [
    ("expiring_today", "Units expiring today", "blood_units.expiry_date = today AVAILABLE", ("waste", "optimizer"), "wastage"),
    ("expiring_24h", "Units expiring in 24 hours", "expiry within 1 day", ("waste", "optimizer"), "wastage"),
    ("expiring_3d", "Units expiring in 3 days", "expiry within 3 days", ("waste", "optimizer"), "wastage"),
    ("expiring_7d", "Units expiring in 7 days", "expiry within 7 days", ("waste", "optimizer"), "wastage"),
    ("historical_expiry_rate", "Historical expiry rate", "expired / (expired+issued) 90d", ("waste",), "wastage"),
    ("component_wastage_rate", "Component-specific wastage rate", "expired+discarded by component", ("waste",), "wastage"),
    ("group_wastage_rate", "Blood-group-specific wastage", "expired+discarded by group", ("waste",), "wastage"),
    ("hospital_wastage_rate", "Hospital-specific wastage", "expired+discarded by org", ("waste",), "wastage"),
    ("avg_inventory_age", "Average age of inventory", "now - collection_date days", ("waste",), "wastage"),
    ("oldest_unit_age", "Oldest available unit age", "max age of AVAILABLE units", ("waste",), "wastage"),
    ("avg_storage_duration", "Average storage duration", "issued/expired age 90d proxy via facts", ("waste",), "wastage"),
    ("discard_frequency", "Discard frequency", "discarded_units 30d mean", ("waste",), "wastage"),
    ("historical_wastage_value", "Historical wastage value", "expired+discarded 90d", ("waste",), "wastage"),
    ("predicted_wastage", "Predicted wastage", "waste model output", ("waste",), "wastage"),
    ("redistribution_opportunity", "Potential redistribution opportunities", "expiring_7d at surplus sites", ("optimizer",), "redistribution"),
])

DONOR = _g("donor", [
    ("donor_blood_group", "Blood group", "donors.blood_group_id", ("donor_response",), "donor_mobilization"),
    ("donor_rh", "Rh type", "blood_groups.code", ("donor_response",), "donor_mobilization"),
    ("donation_history_count", "Donation history", "count(donations)", ("donor_response",), "donor_mobilization"),
    ("last_donation_days", "Days since last donation", "donors.last_donation_date", ("donor_response",), "donor_mobilization"),
    ("donation_frequency", "Donation frequency", "donations per year", ("donor_response",), "donor_mobilization"),
    ("historical_response_rate", "Historical response rate", "non-cancelled donations / appointments", ("donor_response",), "donor_mobilization"),
    ("appointment_attendance_rate", "Appointment attendance rate", "COLLECTION+ / APPOINTMENT+", ("donor_response",), "donor_mobilization"),
    ("cancellation_rate", "Cancellation rate", "REJECTED appointments / all", ("donor_response",), "donor_mobilization"),
    ("donor_lat", "Geographic latitude", "donors.latitude", ("donor_response", "network"), "donor_mobilization"),
    ("donor_lon", "Geographic longitude", "donors.longitude", ("donor_response", "network"), "donor_mobilization"),
    ("distance_to_center", "Distance to collection center", "haversine donor→org", ("donor_response",), "donor_mobilization"),
    ("historical_availability", "Historical availability", "donations weekday pattern", ("donor_response",), "donor_mobilization"),
    ("preferred_center_match", "Preferred donation center match", "mode(donations.organization_id)", ("donor_response",), "donor_mobilization"),
    ("emergency_response_history", "Emergency response history", "donations overlapping URGENT requests", ("donor_response", "emergency"), "donor_mobilization"),
    ("inactivity_days", "Donor inactivity period", "days since last APPROVED donation", ("donor_response",), "donor_mobilization"),
])

HOSPITAL = _g("hospital", [
    ("hospital_lat", "Hospital location lat", "organizations.latitude", ("network", "emergency"), "transport"),
    ("hospital_lon", "Hospital location lon", "organizations.longitude", ("network", "emergency"), "transport"),
    ("hospital_type", "Hospital type", "organizations.organization_type", ("demand",), "demand_forecast"),
    ("bed_capacity", "Bed capacity", "hospitals.beds_count", ("demand", "emergency"), "emergency"),
    ("icu_capacity", "ICU capacity", "hospitals.has_icu", ("demand", "emergency"), "emergency"),
    ("trauma_capacity", "Trauma capacity", "hospitals.has_trauma", ("emergency",), "emergency"),
    ("surgical_volume", "Surgical volume", "hospitals.surgical_volume_monthly", ("demand",), "demand_forecast"),
    ("avg_blood_consumption", "Average blood consumption", "demand_ma_30 at hospital", ("demand",), "demand_forecast"),
    ("hospital_emergency_demand", "Emergency demand", "emergency_request_frequency at hospital", ("emergency",), "emergency"),
    ("group_consumption_profile", "Blood-group consumption profile", "share of demand by group", ("demand",), "seven_day_forecast"),
    ("component_consumption_profile", "Component consumption profile", "share of demand by component", ("demand",), "demand_forecast"),
    ("avg_request_size", "Average request size", "avg_units_per_request 30d", ("demand", "emergency"), "demand_forecast"),
    ("request_frequency", "Request frequency", "request_count 30d", ("demand",), "demand_forecast"),
    ("fulfilment_time_hours", "Request fulfilment time", "transfers.received_at - request.created_at", ("emergency", "transport"), "transport"),
    ("historical_shortages", "Historical shortages", "stockout_frequency at hospital", ("risk",), "shortage"),
    ("historical_cancellations", "Historical cancellations", "blood_requests.status=CANCELLED", ("demand",), "demand_forecast"),
])

GEOGRAPHY = _g("geography", [
    ("distance_bank_hospital", "Distance blood bank to hospital", "haversine orgs", ("optimizer", "emergency"), "transport"),
    ("travel_time_min", "Travel time minutes", "distance / 40kmh * 60", ("optimizer", "transport"), "transport"),
    ("avg_delivery_time_min", "Average delivery time", "transfer received-dispatched", ("transport",), "transport"),
    ("traffic_proxy", "Traffic conditions proxy", "weekend/holiday travel multiplier", ("transport",), "transport"),
    ("road_accessibility", "Road accessibility", "synthetic operational default", ("transport",), "transport"),
    ("nearby_blood_banks", "Nearby blood banks", "count banks within 50km", ("network", "emergency"), "emergency"),
    ("nearby_hospitals", "Nearby hospitals", "count hospitals within 50km", ("network",), "emergency"),
    ("regional_inventory", "Regional inventory", "sum available nearby", ("supply", "emergency"), "emergency"),
    ("regional_demand", "Regional demand", "sum demand_ma_7 nearby", ("demand", "risk"), "shortage"),
    ("regional_shortage_frequency", "Regional shortage frequency", "mean stockout nearby", ("risk",), "shortage"),
    ("donor_density", "Donor density", "eligible donors / area proxy", ("donor_response",), "donor_mobilization"),
    ("population_density_proxy", "Population density proxy", "beds_count regional sum", ("demand",), "demand_forecast"),
    ("historical_emergencies_region", "Historical regional emergencies", "sum emergency requests 90d nearby", ("emergency",), "emergency"),
    ("regional_demand_growth", "Regional demand growth", "mean demand_growth nearby", ("demand", "risk"), "shortage"),
    ("regional_supply_growth", "Regional supply growth", "mean donation trend nearby", ("supply",), "shortage"),
])

EMERGENCY = _g("emergency", [
    ("emergency_freq", "Emergency request frequency", "emergency_request_frequency", ("emergency",), "emergency"),
    ("current_severity", "Current emergency severity", "max pending request priority", ("emergency",), "emergency"),
    ("requested_quantity", "Requested quantity", "sum pending units", ("emergency", "optimizer"), "emergency"),
    ("current_available_qty", "Current available quantity", "available_units local", ("emergency",), "emergency"),
    ("predicted_demand_horizon", "Predicted demand", "demand model 7d", ("emergency", "risk"), "demand_forecast"),
    ("hours_until_required", "Time until required", "min hours to required_by", ("emergency",), "emergency"),
    ("nearby_source_count", "Number of nearby sources", "orgs with compatible stock", ("emergency", "optimizer"), "transport"),
    ("distance_nearest_source", "Distance to nearest source", "min haversine with stock", ("emergency", "transport"), "transport"),
    ("compatible_inventory_nearby", "Compatible inventory nearby", "geolocation compatible units", ("emergency", "optimizer"), "emergency"),
    ("transport_availability", "Transport availability", "1 - dispatch_delay_proxy", ("transport", "emergency"), "transport"),
    ("current_regional_shortage", "Current regional shortage", "max(0, regional_demand - regional_inventory)", ("risk", "emergency"), "shortage"),
    ("simultaneous_requests", "Number of simultaneous requests", "count PENDING requests", ("emergency",), "emergency"),
    ("historical_emergency_demand", "Historical emergency demand", "sum emergency units 90d", ("emergency",), "emergency"),
    ("surge_probability", "Surge probability", "emergency model", ("emergency",), "emergency"),
    ("emergency_fulfilment_probability", "Emergency fulfilment probability", "emergency model", ("emergency",), "emergency"),
])

TRANSPORT = _g("transport", [
    ("tx_distance_km", "Distance km", "haversine sender-receiver", ("optimizer", "transport"), "transport"),
    ("tx_travel_time_min", "Estimated travel time", "distance/speed", ("optimizer", "transport"), "transport"),
    ("vehicle_availability", "Vehicle availability", "operational default/synthetic", ("transport",), "transport"),
    ("driver_availability", "Driver availability", "operational default/synthetic", ("transport",), "transport"),
    ("dispatch_delay_min", "Dispatch delay", "dispatched_at - created_at transfers", ("transport",), "transport"),
    ("historical_delivery_reliability", "Historical delivery reliability", "share RECEIVED vs DISPATCHED", ("transport",), "transport"),
    ("route_reliability", "Route reliability", "1 - cancel rate on pair", ("transport",), "transport"),
    ("current_traffic_multiplier", "Current traffic", "weekend/holiday multiplier", ("transport",), "transport"),
    ("delivery_success_rate", "Delivery success rate", "RECEIVED / (RECEIVED+CANCELLED)", ("transport",), "transport"),
    ("avg_transport_duration_min", "Average transport duration", "received_at - dispatched_at", ("transport", "optimizer"), "transport"),
])

OPERATIONAL = _g("operational", [
    ("temperature_alert", "Temperature conditions/alerts", "synthetic operational default", ("operational",), "recommendation"),
    ("storage_alerts", "Storage alerts", "utilization > 0.9", ("operational", "waste"), "wastage"),
    ("refrigerator_availability", "Refrigerator availability", "synthetic default", ("operational",), "recommendation"),
    ("equipment_failures", "Equipment failures", "synthetic default", ("operational",), "recommendation"),
    ("power_interruptions", "Power interruptions", "synthetic default", ("operational",), "recommendation"),
    ("backup_power", "Backup power availability", "synthetic default", ("operational",), "recommendation"),
    ("storage_capacity", "Storage capacity", "blood_banks.storage_capacity_liters", ("operational", "supply"), "demand_forecast"),
    ("storage_utilization", "Current storage utilization", "sum volume_ml / capacity", ("operational", "waste"), "wastage"),
    ("testing_tat_hours", "Testing turnaround time", "UNDER_TESTING duration proxy", ("operational", "supply"), "shortage"),
    ("processing_tat_hours", "Processing turnaround time", "COLLECTED to AVAILABLE proxy", ("operational", "supply"), "shortage"),
    ("staff_availability", "Staff availability", "synthetic default", ("operational",), "recommendation"),
    ("collection_center_capacity", "Collection-center capacity", "blood_banks.storage_capacity_liters proxy", ("donor_response", "supply"), "donor_mobilization"),
    ("laboratory_workload", "Laboratory workload", "count UNDER_TESTING", ("operational",), "shortage"),
    ("transport_capacity", "Transport capacity", "synthetic default", ("transport",), "transport"),
    ("operational_downtime", "Operational downtime", "synthetic default", ("operational",), "recommendation"),
])

REQUEST = _g("request", [
    ("req_blood_group", "Blood group requested", "blood_requests.blood_group_id", ("emergency",), "emergency"),
    ("req_component", "Component requested", "blood_requests.blood_component_id", ("emergency",), "emergency"),
    ("req_quantity", "Quantity", "blood_requests.units_requested", ("emergency", "optimizer"), "emergency"),
    ("req_required_by_hours", "Required-by time hours", "required_by - now", ("emergency",), "emergency"),
    ("req_is_emergency", "Emergency/non-emergency", "priority HIGH/URGENT", ("emergency",), "emergency"),
    ("req_category", "Request category", "blood_requests.clinical_reason", ("demand",), "demand_forecast"),
    ("req_department_proxy", "Hospital department proxy", "clinical_reason token", ("demand",), "demand_forecast"),
    ("req_historical_pattern", "Historical request pattern", "same org/group/component MA", ("demand",), "demand_forecast"),
    ("req_queue_length", "Current request queue", "count PENDING", ("emergency",), "emergency"),
    ("req_fulfilment_deadline_hours", "Fulfilment deadline", "required_by hours", ("emergency",), "emergency"),
])

DERIVED = _g("derived", [
    ("supply_demand_ratio", "Supply-demand ratio", "available / predicted_demand_7d", ("risk", "optimizer"), "shortage"),
    ("shortage_probability", "Shortage probability", "risk model", ("risk",), "shortage"),
    ("wastage_probability", "Wastage probability", "waste model", ("waste",), "wastage"),
    ("fulfilment_probability", "Fulfilment probability", "emergency model", ("emergency",), "emergency"),
    ("emergency_risk", "Emergency risk", "shortage + urgency + distance + surge", ("emergency",), "emergency"),
    ("network_health_score", "Network health score", "1 - max(shortage, wastage, 1-fulfilment)", ("risk",), "overall"),
])

FEATURE_CATALOG: list[FeatureSpec] = (
    DEMAND + INVENTORY + EXPIRY + DONOR + HOSPITAL + GEOGRAPHY
    + EMERGENCY + TRANSPORT + OPERATIONAL + REQUEST + DERIVED
)

FEATURE_BY_CODE = {f.code: f for f in FEATURE_CATALOG}

# Ordered numeric keys used by tree models (must match train.py).
MODEL_FEATURE_KEYS = [
    "demand_daily", "demand_weekly", "demand_monthly", "demand_trend",
    "demand_ma_7", "demand_ma_30", "demand_ma_90", "demand_volatility",
    "demand_peak", "demand_min", "emergency_requests_avg", "emergency_request_frequency",
    "avg_units_per_request", "weekend_demand", "holiday_demand", "seasonal_demand",
    "demand_growth_rate", "available_units", "reserved_units", "quarantined_units",
    "dispatched_units", "avg_inventory", "min_inventory", "max_inventory",
    "safety_stock", "days_of_supply", "inventory_turnover", "inventory_growth",
    "stockout_frequency", "near_stockout_frequency", "inventory_imbalance",
    "expiring_today", "expiring_24h", "expiring_3d", "expiring_7d",
    "historical_expiry_rate", "avg_inventory_age", "oldest_unit_age",
    "discard_frequency", "nearby_blood_banks", "regional_inventory", "regional_demand",
    "compatible_inventory_nearby", "hours_until_required", "simultaneous_requests",
    "tx_travel_time_min", "storage_utilization", "bed_capacity", "icu_capacity",
    "trauma_capacity", "surgical_volume", "supply_demand_ratio",
]
