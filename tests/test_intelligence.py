"""Tests for the Blood Intelligence Engine:
- Feature catalog & engineering
- Multi-model evaluation (Demand, Risk, Waste, Emergency, Donor)
- Mixed-integer / Greedy Network Optimization
- Explainable contributing factor breakdown
- Executive staff conclusions & 7-day forecast
- API endpoints (/run, /report, /forecast, /wastage, /emergency, /optimize, /donors/mobilize, /features)
"""
import pytest
from app.intelligence.feature_catalog import FEATURE_CATALOG


async def test_feature_catalog_size():
    """Verify that the formal feature catalog contains all ~150+ operational & derived features."""
    assert len(FEATURE_CATALOG) >= 100
    groups = {f.group for f in FEATURE_CATALOG}
    expected_groups = {
        "demand", "inventory", "expiry", "donor", "hospital",
        "geography", "emergency", "transport", "operational",
        "request", "derived"
    }
    assert expected_groups.issubset(groups)


async def test_intelligence_run_and_report(client, admin_headers):
    """Test full intelligence engine run and report generation."""
    # 1. Trigger run
    run_resp = await client.post("/api/v1/intelligence/run", json={"use_llm": False}, headers=admin_headers)
    assert run_resp.status_code == 200
    run_data = run_resp.json()

    assert "overall_status" in run_data
    assert "conclusions" in run_data
    assert "contributing_factors" in run_data
    assert "recommended_transfers" in run_data
    assert len(run_data["conclusions"]) > 0

    # 2. Fetch report
    rep_resp = await client.get("/api/v1/intelligence/report", headers=admin_headers)
    assert rep_resp.status_code == 200
    rep_data = rep_resp.json()
    assert rep_data["overall_status"] in ["CRITICAL", "HIGH_RISK", "WATCH", "STABLE"]
    assert "narrative" in rep_data


async def test_intelligence_endpoints(client, admin_headers):
    """Verify all specialized intelligence endpoints."""
    # Forecast
    f_resp = await client.get("/api/v1/intelligence/forecast", headers=admin_headers)
    assert f_resp.status_code == 200
    assert "forecast" in f_resp.json()

    # Wastage
    w_resp = await client.get("/api/v1/intelligence/wastage", headers=admin_headers)
    assert w_resp.status_code == 200
    assert "cells" in w_resp.json()

    # Emergency
    e_resp = await client.get("/api/v1/intelligence/emergency", headers=admin_headers)
    assert e_resp.status_code == 200
    assert "hotspots" in e_resp.json()

    # Optimization
    o_resp = await client.get("/api/v1/intelligence/optimize", headers=admin_headers)
    assert o_resp.status_code == 200
    assert "transfers" in o_resp.json()

    # Donor Mobilization
    d_resp = await client.get("/api/v1/intelligence/donors/mobilize", headers=admin_headers)
    assert d_resp.status_code == 200
    d_data = d_resp.json()
    assert "eligible_contacts" in d_data
    assert "high_response_pool" in d_data

    # Features inspection (100+ feature matrix)
    feat_resp = await client.get("/api/v1/intelligence/features", headers=admin_headers)
    assert feat_resp.status_code == 200
    feat_data = feat_resp.json()
    assert feat_data["catalog_size"] >= 100
