"""
Nexus-CrimeNet: Graph Intelligence Engine
Phases 2, 3, 4: Temporal Knowledge Graph, Graph Intelligence, Hidden Link Discovery, Network Continuity
"""

import networkx as nx
from backend.data import ENTITIES, TEMPORAL_EDGES

MONTH_ORDER = {"Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4}

class TemporalGraphEngine:
    def __init__(self):
        pass

    def build_graph(self, time_filter: str = "all"):
        """
        Builds a NetworkX graph based on the temporal window.
        time_filter can be: 'all', 'Jan', 'Feb', 'Mar', 'Apr'.
        If 'Jan', edges up to Jan. If 'Feb', edges up to Feb, etc.
        """
        G = nx.Graph()

        # Add all entities as potential nodes
        for person in ENTITIES["persons"]:
            G.add_node(
                person["id"],
                label=person["name"],
                category="Person",
                role_hint=person.get("role_hint", "Network Entity"),
                city=person.get("base_city", "Unknown"),
                color="#3b82f6", # Blue
                shape="dot",
                size=28
            )

        for phone in ENTITIES["phones"]:
            # Only include PH06 if time_filter includes Apr or 'all'
            if phone["id"] == "PH06" and time_filter in ["Jan", "Feb", "Mar"]:
                continue
            G.add_node(
                phone["id"],
                label=phone["label"],
                category="Phone",
                number=phone["number"],
                color="#10b981", # Emerald
                shape="triangle",
                size=18
            )

        for veh in ENTITIES["vehicles"]:
            # Only include VH01 in Mar, Apr or all
            if veh["id"] == "VH01" and time_filter in ["Jan", "Feb"]:
                continue
            G.add_node(
                veh["id"],
                label=f"{veh['reg_number']} ({veh['model']})",
                category="Vehicle",
                reg_number=veh["reg_number"],
                color="#f59e0b", # Amber
                shape="box",
                size=20
            )

        for upi in ENTITIES["upis"]:
            # UPI03, UPI04 appear in Feb/Mar
            if upi["id"] in ["UPI03", "UPI04"] and time_filter == "Jan":
                continue
            G.add_node(
                upi["id"],
                label=f"{upi['vpa']} ({upi['bank']})",
                category="UPI",
                vpa=upi["vpa"],
                color="#8b5cf6", # Purple
                shape="diamond",
                size=20
            )

        for loc in ENTITIES["locations"]:
            G.add_node(
                loc["id"],
                label=loc["name"],
                category="Location",
                color="#ec4899", # Pink
                shape="star",
                size=22
            )

        # Filter edges by time
        target_month_val = MONTH_ORDER.get(time_filter, 99)

        for edge in TEMPORAL_EDGES:
            edge_month_val = MONTH_ORDER.get(edge.get("month", "Jan"), 1)
            if edge_month_val <= target_month_val:
                src = edge["source"]
                tgt = edge["target"]
                if G.has_node(src) and G.has_node(tgt):
                    G.add_edge(
                        src,
                        tgt,
                        id=edge["id"],
                        type=edge["type"],
                        label=edge["label"],
                        weight=edge.get("weight", 1.0),
                        month=edge.get("month"),
                        evidence_id=edge.get("evidence_id"),
                        date=edge.get("date")
                    )

        # Remove isolated non-person nodes to keep graph focused
        to_remove = [n for n in G.nodes() if G.degree(n) == 0 and G.nodes[n].get("category") != "Person"]
        G.remove_nodes_from(to_remove)

        return G

    def get_network_metrics(self, G: nx.Graph):
        """
        Computes PageRank, Betweenness Centrality, and Louvain Communities.
        """
        if len(G) == 0:
            return {}, {}, []

        # PageRank (Network importance / investigation priority)
        try:
            pagerank = nx.pagerank(G, weight="weight")
        except Exception:
            pagerank = {n: 1.0 / len(G) for n in G.nodes()}

        # Betweenness Centrality (Bridge identification)
        try:
            betweenness = nx.betweenness_centrality(G, weight="weight")
        except Exception:
            betweenness = {n: 0.0 for n in G.nodes()}

        # Louvain Community Detection
        try:
            communities = list(nx.community.louvain_communities(G, seed=42))
        except Exception:
            try:
                communities = list(nx.community.greedy_modularity_communities(G))
            except Exception:
                communities = [set(G.nodes())]

        community_map = {}
        for idx, comm in enumerate(communities):
            for node in comm:
                community_map[node] = idx + 1

        return pagerank, betweenness, community_map

    def get_graph_data(self, time_filter: str = "all"):
        """
        Returns JSON-serializable graph payload for Vis.js dashboard rendering.
        """
        G = self.build_graph(time_filter)
        pagerank, betweenness, community_map = self.get_network_metrics(G)

        nodes = []
        for n, data in G.nodes(data=True):
            pr = pagerank.get(n, 0.0)
            bc = betweenness.get(n, 0.0)
            comm_id = community_map.get(n, 1)

            # Assign investigation priority label
            if pr > 0.09:
                inv_priority = "HIGH PRIORITY"
            elif pr > 0.05:
                inv_priority = "MEDIUM PRIORITY"
            else:
                inv_priority = "MONITORING"

            # Assign bridge status
            is_bridge = (bc > 0.35)
            if is_bridge:
                role_designation = "Potential Bridge / Intermediary"
                role_desc = "Connects otherwise weakly connected network communities."
            elif data.get("category") == "Person":
                role_designation = data.get("role_hint", "Network Entity")
                role_desc = f"Active participant in operational cluster #{comm_id}."
            else:
                role_designation = f"Registered {data.get('category')}"
                role_desc = f"Associated infrastructure asset in cluster #{comm_id}."

            node_dict = {
                "id": n,
                "label": data.get("label", n),
                "title": (
                    f"<b>{data.get('label', n)}</b><br>"
                    f"Type: {data.get('category')}<br>"
                    f"Cluster: #{comm_id}<br>"
                    f"PageRank: {pr:.4f}<br>"
                    f"Betweenness Centrality: {bc:.4f}<br>"
                    f"Status: {role_designation}"
                ),
                "category": data.get("category"),
                "color": data.get("color"),
                "shape": data.get("shape", "dot"),
                "size": data.get("size", 20) + int(pr * 120), # scale size with centrality
                "community": comm_id,
                "pagerank": round(pr, 4),
                "betweenness": round(bc, 4),
                "investigation_priority": inv_priority,
                "is_bridge": is_bridge,
                "role_designation": role_designation,
                "role_description": role_desc,
                "city": data.get("city", "N/A"),
                "borderWidth": 3 if is_bridge else 1,
                "borderColor": "#ef4444" if is_bridge else "#ffffff"
            }
            nodes.append(node_dict)

        edges = []
        for u, v, data in G.edges(data=True):
            edge_type = data.get("type", "ASSOCIATED")
            # Style edges
            if edge_type == "CDR":
                edge_color = "#38bdf8" # Sky blue
                style_dashes = False
                width = 3
            elif edge_type in ["UPI", "TRANSACTION"]:
                edge_color = "#a855f7" # Purple
                style_dashes = [5, 5]
                width = 3
            elif edge_type == "LOGISTICS":
                edge_color = "#f59e0b" # Amber
                style_dashes = False
                width = 2
            elif edge_type == "POTENTIAL_CONTINUITY":
                edge_color = "#ef4444" # Red
                style_dashes = [4, 4]
                width = 3
            else:
                edge_color = "#94a3b8" # Slate
                style_dashes = False
                width = 1.5

            edges.append({
                "id": data.get("id", f"{u}-{v}"),
                "from": u,
                "to": v,
                "label": data.get("label", ""),
                "color": {"color": edge_color, "highlight": "#fbbf24"},
                "dashes": style_dashes,
                "width": width,
                "title": f"Relation: {data.get('type')}<br>Evidence: {data.get('evidence_id')}<br>Date: {data.get('date')}",
                "evidence_id": data.get("evidence_id"),
                "type": edge_type,
                "date": data.get("date"),
                "month": data.get("month")
            })

        # Top bridge entity
        bridge_node = max(nodes, key=lambda x: x["betweenness"]) if nodes else None

        # Temporal notes
        temporal_alert = None
        if time_filter == "Jan":
            temporal_alert = "JANUARY: Primary threat origin. Arjun Mehta communicates with Bilal Khan. Extortion FIR-402 filed."
        elif time_filter == "Feb":
            temporal_alert = "FEBRUARY: Financial flow detected. Bilal Khan routes ₹3.5L to Chandan Verma shell entity. No direct Arjun-Chandan link."
        elif time_filter == "Mar":
            temporal_alert = "MARCH: Network expansion detected. Chandan Verma connects to Deepak Rao and safehouse assets."
        elif time_filter in ["Apr", "all"]:
            temporal_alert = "APRIL: Potential network continuity detected! Old burner (+91 98720 54321) decommissioned; new phone (+91 98720 54999) resumes identical contact footprint."

        return {
            "time_filter": time_filter,
            "node_count": len(nodes),
            "edge_count": len(edges),
            "community_count": len(set(n["community"] for n in nodes)) if nodes else 0,
            "top_bridge": bridge_node["label"] if bridge_node else "N/A",
            "top_bridge_id": bridge_node["id"] if bridge_node else "N/A",
            "nodes": nodes,
            "edges": edges,
            "temporal_alert": temporal_alert
        }

    def find_hidden_links(self, source_id: str = "P01", target_id: str = "P03"):
        """
        Discovers multi-hop hidden relationship (e.g. Arjun Mehta -> Bilal Khan -> Chandan Verma).
        """
        G = self.build_graph("all")
        if not (G.has_node(source_id) and G.has_node(target_id)):
            return {"found": False, "message": "Source or Target not found in knowledge graph."}

        has_direct = G.has_edge(source_id, target_id)

        try:
            path = nx.shortest_path(G, source=source_id, target=target_id)
            hops = len(path) - 1

            path_details = []
            path_evidence_ids = []

            for i in range(len(path) - 1):
                u = path[i]
                v = path[i+1]
                edge_data = G.get_edge_data(u, v)
                u_name = G.nodes[u].get("label", u)
                v_name = G.nodes[v].get("label", v)
                evid = edge_data.get("evidence_id")
                if evid:
                    path_evidence_ids.append(evid)

                path_details.append({
                    "hop": i + 1,
                    "from_id": u,
                    "from_name": u_name,
                    "to_id": v,
                    "to_name": v_name,
                    "relation_type": edge_data.get("type"),
                    "label": edge_data.get("label"),
                    "evidence_id": evid,
                    "date": edge_data.get("date")
                })

            # Intermediate bridge nodes
            intermediaries = path[1:-1]
            inter_names = [G.nodes[n].get("label", n) for n in intermediaries]

            return {
                "found": True,
                "is_hidden_link": not has_direct,
                "source_id": source_id,
                "source_name": G.nodes[source_id].get("label", source_id),
                "target_id": target_id,
                "target_name": G.nodes[target_id].get("label", target_id),
                "has_direct_link": has_direct,
                "hop_count": hops,
                "path_node_ids": path,
                "intermediaries": intermediaries,
                "intermediary_names": inter_names,
                "path_hops": path_details,
                "evidence_ids": path_evidence_ids
            }
        except nx.NetworkXNoPath:
            return {
                "found": False,
                "message": f"No path found between {source_id} and {target_id}."
            }

graph_engine = TemporalGraphEngine()
