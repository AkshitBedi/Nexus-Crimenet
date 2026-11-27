"""
Nexus-CrimeNet: AI-Powered Criminal Network Analysis System
FastAPI Application Server
Problem Statement ID: 26189 - Smart India Hackathon 2026
"""

import os
from fastapi import FastAPI, Query, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from typing import Optional

from backend.data import ENTITIES, EVIDENCE_RECORDS, AUTHORIZATION_REGISTRY
from backend.graph_engine import graph_engine
from backend.evidence_engine import evidence_engine
from backend.ledger import ledger_instance

app = FastAPI(
    title="Nexus-CrimeNet API",
    description="Evidence-Grounded Criminal Network Intelligence System",
    version="1.0.0"
)

# Request Models
class AuthCheckRequest(BaseModel):
    officer_id: str = "Analyst-007"
    case_id: str = "FIR-402"
    query_text: str = "Search Network"

class VerifyEvidenceRequest(BaseModel):
    evidence_id: str
    test_tamper: Optional[bool] = False

# API Routes
@app.get("/api/health")
def health_check():
    return {"status": "ONLINE", "system": "Nexus-CrimeNet", "problem_statement": "26189"}

@app.get("/api/officer")
def get_officer():
    officer = AUTHORIZATION_REGISTRY.get("Analyst-007", {})
    return {
        "officer_id": "Analyst-007",
        "officer_full_name": officer.get("officer_full_name", "Insp. Vikramaditya"),
        "role": officer.get("role", "Crime Intelligence Analyst"),
        "clearance_level": officer.get("clearance_level", "Level-3 Special Cell"),
        "authorized_cases": officer.get("authorized_cases", ["FIR-402"])
    }

@app.post("/api/auth/verify-case")
def verify_case_authorization(req: AuthCheckRequest):
    result = ledger_instance.check_authorization(
        officer_id=req.officer_id,
        case_id=req.case_id,
        query_text=req.query_text
    )
    return result

@app.get("/api/graph")
def get_graph(time_filter: str = Query("all", description="Time slice: all, Jan, Feb, Mar, Apr")):
    data = graph_engine.get_graph_data(time_filter)
    return data

@app.get("/api/hidden-link")
def find_hidden_link(source_id: str = Query("P01"), target_id: str = Query("P03")):
    hidden_link = graph_engine.find_hidden_links(source_id, target_id)
    evaluation = evidence_engine.evaluate_relationship(
        source_id=source_id,
        target_id=target_id,
        path_nodes=hidden_link.get("path_node_ids") if hidden_link.get("found") else None
    )
    return {
        "hidden_link": hidden_link,
        "evidence_evaluation": evaluation
    }

@app.get("/api/relationship/evaluate")
def evaluate_relationship(source_id: str = Query("P01"), target_id: str = Query("P03")):
    return evidence_engine.evaluate_relationship(source_id, target_id)

@app.get("/api/evidence/{evidence_id}")
def get_evidence_record(evidence_id: str):
    rec = EVIDENCE_RECORDS.get(evidence_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Evidence not found")
    return rec

@app.post("/api/evidence/verify")
def verify_evidence(req: VerifyEvidenceRequest):
    result = ledger_instance.verify_evidence(req.evidence_id, test_tamper=bool(req.test_tamper))
    return result

@app.get("/api/audit")
def get_audit_trail():
    return {"audit_trail": ledger_instance.get_audit_trail()}

@app.get("/api/search")
def search_entities(q: str = Query("", description="Search term")):
    q_lower = q.lower().strip()
    results = []

    for p in ENTITIES["persons"]:
        if q_lower in p["name"].lower() or q_lower in p["id"].lower() or q_lower in p.get("role_hint", "").lower():
            results.append({
                "id": p["id"],
                "label": p["name"],
                "category": "Person",
                "role_hint": p.get("role_hint"),
                "city": p.get("base_city")
            })

    for ph in ENTITIES["phones"]:
        if q_lower in ph["number"] or q_lower in ph["label"].lower():
            results.append({
                "id": ph["id"],
                "label": ph["label"],
                "category": "Phone",
                "number": ph["number"]
            })

    for v in ENTITIES["vehicles"]:
        if q_lower in v["reg_number"].lower() or q_lower in v["model"].lower():
            results.append({
                "id": v["id"],
                "label": f"{v['reg_number']} ({v['model']})",
                "category": "Vehicle",
                "reg_number": v["reg_number"]
            })

    for u in ENTITIES["upis"]:
        if q_lower in u["vpa"].lower() or q_lower in u["bank"].lower():
            results.append({
                "id": u["id"],
                "label": u["vpa"],
                "category": "UPI",
                "bank": u["bank"]
            })

    for loc in ENTITIES["locations"]:
        if q_lower in loc["name"].lower():
            results.append({
                "id": loc["id"],
                "label": loc["name"],
                "category": "Location"
            })

    return {"results": results, "query": q}

# Serve static frontend
static_dir = os.path.join(os.path.dirname(__file__), "static")
if os.path.exists(static_dir):
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

@app.get("/")
def serve_index():
    index_file = os.path.join(os.path.dirname(__file__), "static", "index.html")
    if os.path.exists(index_file):
        return FileResponse(index_file)
    return {"message": "Nexus-CrimeNet backend running. Static index.html not yet deployed."}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="127.0.0.1", port=8000, reload=False)
