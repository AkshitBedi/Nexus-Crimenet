"""
Nexus-CrimeNet: Evidence Intelligence Engine
Phase 5: Explainable Link Assessment, Signals, Restraint & Provenance
"""

from backend.data import EVIDENCE_RECORDS, ENTITIES

class EvidenceIntelligenceEngine:
    def __init__(self):
        pass

    def evaluate_relationship(self, source_id: str, target_id: str, path_nodes: list = None, edges: list = None) -> dict:
        """
        Synthesizes supporting signals, contradictory signals, confidence score,
        and restraint mechanisms for an assessed relationship.
        """
        # Resolve names
        entity_lookup = {}
        for cat in ["persons", "phones", "vehicles", "upis", "locations"]:
            for item in ENTITIES.get(cat, []):
                name = item.get("name") or item.get("number") or item.get("reg_number") or item.get("vpa")
                entity_lookup[item["id"]] = {
                    "id": item["id"],
                    "name": name,
                    "category": item.get("category", cat)
                }

        s_ent = entity_lookup.get(source_id, {"name": source_id, "category": "Entity"})
        t_ent = entity_lookup.get(target_id, {"name": target_id, "category": "Entity"})

        # Case 1: The Core Demo Discovery: Arjun Mehta (P01) <-> Chandan Verma (P03)
        if {source_id, target_id} == {"P01", "P03"}:
            return {
                "source_id": source_id,
                "target_id": target_id,
                "source_name": s_ent["name"],
                "target_name": t_ent["name"],
                "relationship_type": "Potential Indirect Association",
                "path_display": "Arjun Mehta  --[CDR]-->  Bilal Khan  --[UPI]-->  Chandan Verma",
                "hops": 2,
                "path": ["P01", "P02", "P03"],
                "path_labels": ["Arjun Mehta", "Bilal Khan (Bridge)", "Chandan Verma"],
                "confidence": 87,
                "confidence_label": "87% (Evidence-backed assessment)",
                "assessment": "Potential indirect association via financial & communications conduit",
                "restraint_applied": False,
                "restraint_notice": "Requires investigator verification prior to formal procedural action.",
                "evidence_ids": ["FIR-402", "CDR-1827", "CDR-1828", "UPI-881", "UPI-882"],
                "supporting_signals": [
                    {
                        "signal": "Repeated Technical Surveillance Communication",
                        "detail": "4 call events between Arjun Mehta (+91 98110 23451) and Bilal Khan (+91 98720 54321)",
                        "evidence_id": "CDR-1827",
                        "status": "POSITIVE"
                    },
                    {
                        "signal": "Structured High-Value Financial Layering",
                        "detail": "₹3,50,000 transferred in 2 transactions from Bilal Khan (bk.logistics@okicici) to Chandan Verma shell entity (verma.trading@axisbank)",
                        "evidence_id": "UPI-881",
                        "status": "POSITIVE"
                    },
                    {
                        "signal": "Temporal Correlation Sequence",
                        "detail": "Extortion call burst (Jan 14-16) preceded financial transfers (Feb 10-18) within active operational cycle",
                        "evidence_id": "FIR-402",
                        "status": "POSITIVE"
                    },
                    {
                        "signal": "Intermediary Network Centrality",
                        "detail": "Bilal Khan exhibits top betweenness centrality (0.64), structurally bridging extortion cell to operational shell cluster",
                        "evidence_id": "LOC-442",
                        "status": "POSITIVE"
                    }
                ],
                "contradictory_signals": [
                    {
                        "signal": "Absence of Direct Person-to-Person Communication",
                        "detail": "Zero direct CDR calls, SMS, or messaging records exist between Arjun Mehta and Chandan Verma",
                        "impact": "Precludes assumption of direct conspiracy; demands bridge confirmation"
                    },
                    {
                        "signal": "Geographical Dispersion of Physical Footprints",
                        "detail": "Arjun Mehta operates strictly within New Delhi (Connaught Place), whereas Chandan Verma operations anchor in Noida Sector 18",
                        "impact": "Indicates decoupled functional cells rather than co-located execution"
                    }
                ],
                "investigator_guidance": "Recommended next step: Issue authorized Section 91 CrPC notice to Axis Bank for KYC records of verma.trading@axisbank."
            }

        # Case 2: Arjun Mehta (P01) <-> Bilal Khan (P02)
        elif {source_id, target_id} == {"P01", "P02"}:
            return {
                "source_id": source_id,
                "target_id": target_id,
                "source_name": s_ent["name"],
                "target_name": t_ent["name"],
                "relationship_type": "Direct Telecommunications Associate",
                "path_display": "Arjun Mehta  --[CDR]-->  Bilal Khan",
                "hops": 1,
                "path": ["P01", "P02"],
                "path_labels": ["Arjun Mehta", "Bilal Khan"],
                "confidence": 92,
                "confidence_label": "92% (High-density CDR correlation)",
                "assessment": "Active operational communications coordination",
                "restraint_applied": False,
                "restraint_notice": "Requires investigator verification.",
                "evidence_ids": ["CDR-1827", "CDR-1828", "FIR-402"],
                "supporting_signals": [
                    {
                        "signal": "Bi-directional Call Frequency",
                        "detail": "Surveillance shows 4 calls, aggregate duration 1,070 seconds during extortion window",
                        "evidence_id": "CDR-1827",
                        "status": "POSITIVE"
                    },
                    {
                        "signal": "Late Night Tower Synchronization",
                        "detail": "Calls coordinated immediately following threat delivery to complainant",
                        "evidence_id": "CDR-1828",
                        "status": "POSITIVE"
                    }
                ],
                "contradictory_signals": [
                    {
                        "signal": "No Documented Direct Bank Transfers",
                        "detail": "No UPI or IMPS transactions recorded directly between Arjun's HDFC and Bilal's ICICI accounts",
                        "impact": "Indicates operational compartmentalization"
                    }
                ],
                "investigator_guidance": "Examine tower dump data for tower TWR-GGN-CYB-09."
            }

        # Case 3: Bilal Khan (P02) <-> Chandan Verma (P03)
        elif {source_id, target_id} == {"P02", "P03"}:
            return {
                "source_id": source_id,
                "target_id": target_id,
                "source_name": s_ent["name"],
                "target_name": t_ent["name"],
                "relationship_type": "Direct Financial Intermediary Flow",
                "path_display": "Bilal Khan  --[UPI]-->  Chandan Verma",
                "hops": 1,
                "path": ["P02", "P03"],
                "path_labels": ["Bilal Khan", "Chandan Verma"],
                "confidence": 89,
                "confidence_label": "89% (Verified Banking Switch Records)",
                "assessment": "High-volume fund layering via shell logistics account",
                "restraint_applied": False,
                "restraint_notice": "Requires investigator verification.",
                "evidence_ids": ["UPI-881", "UPI-882", "UPI-940"],
                "supporting_signals": [
                    {
                        "signal": "Multiple Structured Transactions",
                        "detail": "Aggregated transfers of ₹5,30,000 across Feb and April 2026",
                        "evidence_id": "UPI-881",
                        "status": "POSITIVE"
                    },
                    {
                        "signal": "Commercial Shell Camouflage",
                        "detail": "Transactions coded under freight logistics despite zero physical shipping manifests",
                        "evidence_id": "UPI-882",
                        "status": "POSITIVE"
                    }
                ],
                "contradictory_signals": [
                    {
                        "signal": "Minimal Voice Call History",
                        "detail": "Infrequent voice calls on primary registered SIM; indicates reliance on encrypted VoIP or couriers",
                        "impact": "Communications may use out-of-band channels"
                    }
                ],
                "investigator_guidance": "Freeze beneficiary account at Axis Bank under CrPC 102."
            }

        # Case 4: Weak or Unconnected Pair -> Restraint Mechanism Demonstration!
        else:
            return {
                "source_id": source_id,
                "target_id": target_id,
                "source_name": s_ent["name"],
                "target_name": t_ent["name"],
                "relationship_type": "Tentative / Distant Network Correlation",
                "path_display": f"{s_ent['name']}  --[...]-->  {t_ent['name']}",
                "hops": len(path_nodes) - 1 if path_nodes else 3,
                "path": path_nodes or [source_id, target_id],
                "path_labels": [entity_lookup.get(n, {}).get("name", n) for n in (path_nodes or [source_id, target_id])],
                "confidence": 23,
                "confidence_label": "23% (Below threshold)",
                "assessment": "Insufficient evidence — investigator verification required.",
                "restraint_applied": True,
                "restraint_notice": "⚠ INSUFFICIENT EVIDENCE — SYSTEM RESTRAINED: Confidence score falls below investigative threshold. No conclusive association can be made.",
                "evidence_ids": [],
                "supporting_signals": [
                    {
                        "signal": "Weak Multi-Hop Network Adjacency",
                        "detail": "Entities separated by 3 or more degrees of separation in peripheral cluster",
                        "evidence_id": "N/A",
                        "status": "NEUTRAL"
                    }
                ],
                "contradictory_signals": [
                    {
                        "signal": "Absence of Corroborating Physical or Financial Evidence",
                        "detail": "Zero intersecting CDR, banking, ANPR or FIR mentions within surveillance window",
                        "impact": "High risk of spurious correlation without field corroboration"
                    }
                ],
                "investigator_guidance": "Do NOT initiate coercive investigative steps solely on graph proximity."
            }

evidence_engine = EvidenceIntelligenceEngine()
