"""
Nexus-CrimeNet: Synthetic Universe Data
Problem Statement ID: 26189 - AI-Powered Criminal Network Analysis System
All data is 100% fictional and synthetic.
"""

ENTITIES = {
    "persons": [
        {
            "id": "P01",
            "name": "Arjun Mehta",
            "role_hint": "Primary Subject / Investigation Priority",
            "primary_phone": "PH01",
            "upi": "UPI01",
            "base_city": "New Delhi",
            "category": "Person"
        },
        {
            "id": "P02",
            "name": "Bilal Khan",
            "role_hint": "Potential Bridge / Logistics Intermediary",
            "primary_phone": "PH02",
            "secondary_phone": "PH06",
            "upi": "UPI02",
            "vehicle": "VH02",
            "base_city": "Gurugram",
            "category": "Person"
        },
        {
            "id": "P03",
            "name": "Chandan Verma",
            "role_hint": "Shell Business Operator / Subgroup Coordinator",
            "primary_phone": "PH03",
            "upi": "UPI03",
            "base_city": "Noida",
            "category": "Person"
        },
        {
            "id": "P04",
            "name": "Deepak Rao",
            "role_hint": "Transport Fleet Manager",
            "primary_phone": "PH04",
            "vehicle": "VH01",
            "upi": "UPI04",
            "base_city": "Noida",
            "category": "Person"
        },
        {
            "id": "P05",
            "name": "Esha Singh",
            "role_hint": "Safehouse Lessor / Property Custodian",
            "primary_phone": "PH05",
            "base_city": "Noida",
            "category": "Person"
        },
        {
            "id": "P06",
            "name": "Farhan Ali",
            "role_hint": "Call Coordination Associate",
            "primary_phone": "PH07",
            "base_city": "Faridabad",
            "category": "Person"
        },
        {
            "id": "P07",
            "name": "Gaurav Sharma",
            "role_hint": "Account Mule / Transactor",
            "primary_phone": "PH08",
            "base_city": "Ghaziabad",
            "category": "Person"
        }
    ],
    "phones": [
        {"id": "PH01", "number": "+91 98110 23451", "owner": "P01", "label": "+91 98110 23451 (Arjun)", "category": "Phone"},
        {"id": "PH02", "number": "+91 98720 54321", "owner": "P02", "label": "+91 98720 54321 (Bilal - Old)", "category": "Phone"},
        {"id": "PH03", "number": "+91 98230 11223", "owner": "P03", "label": "+91 98230 11223 (Chandan)", "category": "Phone"},
        {"id": "PH04", "number": "+91 98340 99887", "owner": "P04", "label": "+91 98340 99887 (Deepak)", "category": "Phone"},
        {"id": "PH05", "number": "+91 98550 44332", "owner": "P05", "label": "+91 98550 44332 (Esha)", "category": "Phone"},
        {"id": "PH06", "number": "+91 98720 54999", "owner": "P02", "label": "+91 98720 54999 (Bilal - New)", "category": "Phone"},
        {"id": "PH07", "number": "+91 98990 66778", "owner": "P06", "label": "+91 98990 66778 (Farhan)", "category": "Phone"},
        {"id": "PH08", "number": "+91 98123 77889", "owner": "P07", "label": "+91 98123 77889 (Gaurav)", "category": "Phone"}
    ],
    "vehicles": [
        {"id": "VH01", "reg_number": "DL01AB4321", "model": "White Scorpio SUV", "owner": "P04", "category": "Vehicle"},
        {"id": "VH02", "reg_number": "HR26DK8899", "model": "Dark Sedan", "owner": "P02", "category": "Vehicle"},
        {"id": "VH03", "reg_number": "UP16Z1234", "model": "Commercial Delivery Van", "owner": "P03", "category": "Vehicle"}
    ],
    "upis": [
        {"id": "UPI01", "vpa": "mehta.arjun@okhdfc", "bank": "HDFC Bank", "holder": "P01", "category": "UPI"},
        {"id": "UPI02", "vpa": "bk.logistics@okicici", "bank": "ICICI Bank", "holder": "P02", "category": "UPI"},
        {"id": "UPI03", "vpa": "verma.trading@axisbank", "bank": "Axis Bank", "holder": "P03", "category": "UPI"},
        {"id": "UPI04", "vpa": "rao.trans@sbi", "bank": "State Bank of India", "holder": "P04", "category": "UPI"}
    ],
    "locations": [
        {"id": "LOC01", "name": "Connaught Place, New Delhi", "type": "Demand/Threat Zone", "category": "Location"},
        {"id": "LOC02", "name": "Sector 18, Noida", "type": "Safehouse / Hub", "category": "Location"},
        {"id": "LOC03", "name": "Cyber Hub, Gurugram", "type": "Intermediary Meeting Area", "category": "Location"}
    ]
}

# Raw synthetic evidence records (canonical payload for SHA-256 ledger hashing)
EVIDENCE_RECORDS = {
    "FIR-402": {
        "evidence_id": "FIR-402",
        "type": "FIR",
        "case_id": "FIR-402",
        "source": "State Police Crime Branch / CCTNS Node DL-04",
        "timestamp": "2026-01-10T10:30:00Z",
        "title": "FIR No. 402/2026: Interstate Extortion & Criminal Intimidation",
        "narrative": (
            "Complainant Vivek Sharma reported systematic extortion calls demanding ₹50,00,000. "
            "Technical surveillance traced caller originating from mobile +91 98110 23451 registered to Arjun Mehta. "
            "Suspect identified near Connaught Place, New Delhi. Mobile coordinates indicate coordinated external handling."
        ),
        "entities_extracted": [
            {"entity": "Arjun Mehta", "type": "PERSON"},
            {"entity": "+91 98110 23451", "type": "PHONE"},
            {"entity": "Connaught Place, New Delhi", "type": "LOC"},
            {"entity": "FIR-402", "type": "CASE"}
        ]
    },
    "CDR-1827": {
        "evidence_id": "CDR-1827",
        "type": "CDR",
        "case_id": "FIR-402",
        "source": "Telecom Service Provider Gateway (Authorized Section 92 CrPC)",
        "timestamp": "2026-01-14T11:42:00Z",
        "caller": "+91 98110 23451",
        "caller_name": "Arjun Mehta",
        "receiver": "+91 98720 54321",
        "receiver_name": "Bilal Khan",
        "duration_sec": 340,
        "cell_tower": "TWR-DL-CP-42",
        "details": "Frequent outbound voice call sequence between primary subject Arjun Mehta and Bilal Khan."
    },
    "CDR-1828": {
        "evidence_id": "CDR-1828",
        "type": "CDR",
        "case_id": "FIR-402",
        "source": "Telecom Service Provider Gateway (Authorized Section 92 CrPC)",
        "timestamp": "2026-01-15T19:15:00Z",
        "caller": "+91 98720 54321",
        "caller_name": "Bilal Khan",
        "receiver": "+91 98110 23451",
        "receiver_name": "Arjun Mehta",
        "duration_sec": 520,
        "cell_tower": "TWR-GGN-CYB-09",
        "details": "Inbound return call from Bilal Khan to Arjun Mehta following threat demand window."
    },
    "UPI-881": {
        "evidence_id": "UPI-881",
        "type": "UPI",
        "case_id": "FIR-402",
        "source": "Financial Intelligence Unit / NPCI Switch Audit",
        "timestamp": "2026-02-10T14:22:15Z",
        "sender_vpa": "bk.logistics@okicici",
        "sender_name": "Bilal Khan",
        "receiver_vpa": "verma.trading@axisbank",
        "receiver_name": "Chandan Verma",
        "amount_inr": 150000.0,
        "mode": "UPI / P2P",
        "ref_no": "NPCI-TXN-20260210-881",
        "remarks": "Commercial Freight Invoice Settlement (Identified as Shell Transaction)"
    },
    "UPI-882": {
        "evidence_id": "UPI-882",
        "type": "UPI",
        "case_id": "FIR-402",
        "source": "Financial Intelligence Unit / NPCI Switch Audit",
        "timestamp": "2026-02-18T16:45:00Z",
        "sender_vpa": "bk.logistics@okicici",
        "sender_name": "Bilal Khan",
        "receiver_vpa": "verma.trading@axisbank",
        "receiver_name": "Chandan Verma",
        "amount_inr": 200000.0,
        "mode": "UPI / P2P",
        "ref_no": "NPCI-TXN-20260218-882",
        "remarks": "Equipment Rental (Secondary Layering Transfer)"
    },
    "LOC-442": {
        "evidence_id": "LOC-442",
        "type": "LOCATION_GEO",
        "case_id": "FIR-402",
        "source": "Cellular Geofencing & Tower Correlation",
        "timestamp": "2026-03-04T12:00:00Z",
        "location": "Sector 18, Noida",
        "participants": ["Chandan Verma", "Deepak Rao"],
        "details": "Concurrent cell tower presence detected at Sector 18 Noida within 15-minute window."
    },
    "ANPR-501": {
        "evidence_id": "ANPR-501",
        "type": "VEHICLE_ANPR",
        "case_id": "FIR-402",
        "source": "State Highway Automated Number Plate Recognition (ANPR)",
        "timestamp": "2026-03-04T11:20:00Z",
        "vehicle_reg": "DL01AB4321",
        "owner_name": "Deepak Rao",
        "toll_location": "DND Flyway Plaza - Sector 18 Exit",
        "details": "Scorpio SUV captured entering Noida Sector 18 meeting point."
    },
    "CDR-2041": {
        "evidence_id": "CDR-2041",
        "type": "CDR",
        "case_id": "FIR-402",
        "source": "Telecom Service Provider Gateway",
        "timestamp": "2026-03-05T14:10:00Z",
        "caller": "+91 98340 99887",
        "caller_name": "Deepak Rao",
        "receiver": "+91 98550 44332",
        "receiver_name": "Esha Singh",
        "duration_sec": 180,
        "cell_tower": "TWR-NOIDA-SEC18",
        "details": "Coordination call between transport manager Deepak Rao and safehouse custodian Esha Singh."
    },
    "CDR-3105": {
        "evidence_id": "CDR-3105",
        "type": "CDR",
        "case_id": "FIR-402",
        "source": "Telecom Service Provider Gateway",
        "timestamp": "2026-04-02T10:15:00Z",
        "caller": "+91 98720 54999",
        "caller_name": "Bilal Khan (New Burner PH06)",
        "receiver": "+91 98110 23451",
        "receiver_name": "Arjun Mehta",
        "duration_sec": 415,
        "cell_tower": "TWR-GGN-CYB-09",
        "details": "New phone number appears communicating with Arjun Mehta from identical tower sector as retired PH02."
    },
    "UPI-940": {
        "evidence_id": "UPI-940",
        "type": "UPI",
        "case_id": "FIR-402",
        "source": "Financial Intelligence Unit / NPCI Switch Audit",
        "timestamp": "2026-04-06T18:30:00Z",
        "sender_vpa": "bk.logistics@okicici",
        "sender_name": "Bilal Khan",
        "receiver_vpa": "verma.trading@axisbank",
        "receiver_name": "Chandan Verma",
        "amount_inr": 180000.0,
        "mode": "UPI / P2P",
        "ref_no": "NPCI-TXN-20260406-940",
        "remarks": "Recurring transfer to Chandan Verma shell entity from Bilal Khan."
    }
}

# Graph edges categorized by month / phase
TEMPORAL_EDGES = [
    # JANUARY 2026: Arjun <-> Bilal initial communication & case filing
    {
        "id": "E01",
        "source": "P01",
        "target": "PH01",
        "type": "HAS_PHONE",
        "label": "Registered Phone",
        "weight": 1.0,
        "month": "Jan",
        "evidence_id": "FIR-402",
        "date": "2026-01-10"
    },
    {
        "id": "E02",
        "source": "P01",
        "target": "UPI01",
        "type": "OWNS_ACCOUNT",
        "label": "Bank Account",
        "weight": 1.0,
        "month": "Jan",
        "evidence_id": "FIR-402",
        "date": "2026-01-10"
    },
    {
        "id": "E03",
        "source": "P01",
        "target": "LOC01",
        "type": "ASSOCIATED_LOCATION",
        "label": "Extortion Incident",
        "weight": 0.85,
        "month": "Jan",
        "evidence_id": "FIR-402",
        "date": "2026-01-10"
    },
    {
        "id": "E04",
        "source": "P02",
        "target": "PH02",
        "type": "HAS_PHONE",
        "label": "Active Device",
        "weight": 1.0,
        "month": "Jan",
        "evidence_id": "CDR-1827",
        "date": "2026-01-14"
    },
    {
        "id": "E05",
        "source": "P01",
        "target": "P02",
        "type": "CDR",
        "label": "Repeated CDR Calls (4x)",
        "weight": 0.90,
        "month": "Jan",
        "evidence_id": "CDR-1827",
        "date": "2026-01-14"
    },
    {
        "id": "E06",
        "source": "P02",
        "target": "VH02",
        "type": "OWNS_VEHICLE",
        "label": "Vehicle Reg",
        "weight": 0.8,
        "month": "Jan",
        "evidence_id": "CDR-1828",
        "date": "2026-01-15"
    },

    # FEBRUARY 2026: Bilal <-> Chandan Hawala Transfers
    {
        "id": "E07",
        "source": "P02",
        "target": "UPI02",
        "type": "OWNS_ACCOUNT",
        "label": "Intermediary Account",
        "weight": 1.0,
        "month": "Feb",
        "evidence_id": "UPI-881",
        "date": "2026-02-10"
    },
    {
        "id": "E08",
        "source": "P03",
        "target": "UPI03",
        "type": "OWNS_ACCOUNT",
        "label": "Shell Account",
        "weight": 1.0,
        "month": "Feb",
        "evidence_id": "UPI-881",
        "date": "2026-02-10"
    },
    {
        "id": "E09",
        "source": "P03",
        "target": "PH03",
        "type": "HAS_PHONE",
        "label": "Registered Phone",
        "weight": 1.0,
        "month": "Feb",
        "evidence_id": "UPI-881",
        "date": "2026-02-10"
    },
    {
        "id": "E10",
        "source": "P02",
        "target": "P03",
        "type": "UPI",
        "label": "UPI Transfers (₹3.5L)",
        "weight": 0.88,
        "month": "Feb",
        "evidence_id": "UPI-881",
        "date": "2026-02-10"
    },
    {
        "id": "E11",
        "source": "UPI02",
        "target": "UPI03",
        "type": "TRANSACTION",
        "label": "Transfers ₹1.5L + ₹2.0L",
        "weight": 0.92,
        "month": "Feb",
        "evidence_id": "UPI-882",
        "date": "2026-02-18"
    },

    # MARCH 2026: Chandan <-> Deepak <-> Esha operations & logistics
    {
        "id": "E12",
        "source": "P04",
        "target": "VH01",
        "type": "OWNS_VEHICLE",
        "label": "Fleet Vehicle",
        "weight": 1.0,
        "month": "Mar",
        "evidence_id": "ANPR-501",
        "date": "2026-03-04"
    },
    {
        "id": "E13",
        "source": "P04",
        "target": "PH04",
        "type": "HAS_PHONE",
        "label": "Registered Phone",
        "weight": 1.0,
        "month": "Mar",
        "evidence_id": "CDR-2041",
        "date": "2026-03-05"
    },
    {
        "id": "E14",
        "source": "P03",
        "target": "P04",
        "type": "LOGISTICS",
        "label": "Shared Vehicle & ANPR",
        "weight": 0.82,
        "month": "Mar",
        "evidence_id": "ANPR-501",
        "date": "2026-03-04"
    },
    {
        "id": "E15",
        "source": "P03",
        "target": "LOC02",
        "type": "ASSOCIATED_LOCATION",
        "label": "Safehouse Co-presence",
        "weight": 0.85,
        "month": "Mar",
        "evidence_id": "LOC-442",
        "date": "2026-03-04"
    },
    {
        "id": "E16",
        "source": "P04",
        "target": "LOC02",
        "type": "ASSOCIATED_LOCATION",
        "label": "Safehouse Co-presence",
        "weight": 0.85,
        "month": "Mar",
        "evidence_id": "LOC-442",
        "date": "2026-03-04"
    },
    {
        "id": "E17",
        "source": "P05",
        "target": "PH05",
        "type": "HAS_PHONE",
        "label": "Registered Phone",
        "weight": 1.0,
        "month": "Mar",
        "evidence_id": "CDR-2041",
        "date": "2026-03-05"
    },
    {
        "id": "E18",
        "source": "P04",
        "target": "P05",
        "type": "CDR",
        "label": "Logistics Call",
        "weight": 0.75,
        "month": "Mar",
        "evidence_id": "CDR-2041",
        "date": "2026-03-05"
    },
    {
        "id": "E19",
        "source": "P05",
        "target": "LOC02",
        "type": "PROPERTY_LEASE",
        "label": "Property Custody",
        "weight": 0.80,
        "month": "Mar",
        "evidence_id": "LOC-442",
        "date": "2026-03-06"
    },

    # APRIL 2026: Network Continuity & Shadow Anchoring
    {
        "id": "E20",
        "source": "P02",
        "target": "PH06",
        "type": "POTENTIAL_CONTINUITY",
        "label": "Burner Shift (+91 98720 54999)",
        "weight": 0.78,
        "month": "Apr",
        "evidence_id": "CDR-3105",
        "date": "2026-04-02"
    },
    {
        "id": "E21",
        "source": "PH06",
        "target": "P01",
        "type": "CDR",
        "label": "Re-established Contact",
        "weight": 0.85,
        "month": "Apr",
        "evidence_id": "CDR-3105",
        "date": "2026-04-02"
    },
    {
        "id": "E22",
        "source": "P02",
        "target": "P03",
        "type": "UPI",
        "label": "Recurring Transfer ₹1.8L",
        "weight": 0.89,
        "month": "Apr",
        "evidence_id": "UPI-940",
        "date": "2026-04-06"
    }
]

# Case-bound authorization registry
AUTHORIZATION_REGISTRY = {
    "Analyst-007": {
        "officer_name": "Analyst-007",
        "officer_full_name": "Insp. Vikramaditya (Cyber Cell)",
        "role": "Crime Intelligence Analyst",
        "clearance_level": "Level-3 Special Cell",
        "authorized_cases": ["FIR-402", "FIR-108"],
        "token_valid_until": "2026-12-31T23:59:59Z"
    }
}
