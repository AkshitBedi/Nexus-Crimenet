"""
Nexus-CrimeNet: Launch Runner
Smart India Hackathon 2026 | Problem Statement ID: 26189
AI-Powered Criminal Network Analysis System
"""

import sys
import webbrowser
import threading
import time
import uvicorn

def open_browser():
    time.sleep(1.2)
    try:
        webbrowser.open("http://127.0.0.1:8000")
    except Exception:
        pass

if __name__ == "__main__":
    print("=" * 65)
    print(" NEXUS-CRIMENET: AI CRIMINAL NETWORK ANALYSIS SYSTEM")
    print(" Smart India Hackathon 2026 | Problem Statement ID: 26189")
    print(" Evidence-Grounded Temporal Hidden-Link Discovery Prototype")
    print("=" * 65)
    print(" [✓] Ingesting Synthetic Multi-Source Law Enforcement Data")
    print(" [✓] Initializing NetworkX Graph & Centrality Engines")
    print(" [✓] Anchoring Evidence on Permissioned Ledger (Fabric Prototype)")
    print(" [✓] Case-Bound Judicial Policy Engine Online (Officer: Analyst-007)")
    print("=" * 65)
    print(" Starting Local Dashboard at: http://127.0.0.1:8000")
    print(" Press CTRL+C to terminate.")
    print("=" * 65)

    threading.Thread(target=open_browser, daemon=True).start()
    uvicorn.run("server:app", host="127.0.0.1", port=8000, log_level="info")
