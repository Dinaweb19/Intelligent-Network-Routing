from __future__ import annotations

import csv
import io
import json
import math
import random
import sqlite3
import time
from datetime import datetime, timezone
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import networkx as nx
from flask import Flask, jsonify, make_response, render_template, request

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "network_simulator.db"
app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False


@contextmanager
def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def init_db() -> None:
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS nodes (
            id TEXT PRIMARY KEY, label TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'Router'
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL, target TEXT NOT NULL,
            latency_ms REAL NOT NULL, bandwidth_mbps REAL NOT NULL,
            congestion REAL NOT NULL DEFAULT 0, loss_rate REAL NOT NULL DEFAULT 0,
            failed INTEGER NOT NULL DEFAULT 0,
            UNIQUE(source, target),
            FOREIGN KEY(source) REFERENCES nodes(id),
            FOREIGN KEY(target) REFERENCES nodes(id)
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS packet_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL, source TEXT NOT NULL, destination TEXT NOT NULL,
            algorithm TEXT NOT NULL, sent INTEGER NOT NULL, delivered INTEGER NOT NULL,
            dropped INTEGER NOT NULL, avg_delay_ms REAL NOT NULL,
            throughput_mbps REAL NOT NULL, packet_size_kb REAL NOT NULL
        )""")
        count = con.execute("SELECT COUNT(*) FROM nodes").fetchone()[0]
        if count == 0:
            seed_nodes = [
                ("A", "Admin Router", "Router"), ("B", "Academic Router", "Router"),
                ("C", "Library Router", "Router"), ("D", "Lab Router", "Router"),
                ("E", "Server Room", "Server"), ("F", "Internet Gateway", "Gateway")
            ]
            con.executemany("INSERT INTO nodes(id,label,kind) VALUES(?,?,?)", seed_nodes)
            seed_links = [
                ("A", "B", 5, 100, 5, 0, 0), ("A", "C", 9, 50, 10, 0, 0),
                ("B", "D", 4, 100, 10, 0, 0), ("C", "D", 2, 80, 0, 0, 0),
                ("D", "E", 6, 100, 15, 0, 0), ("B", "E", 15, 30, 20, 0, 0),
                ("E", "F", 3, 200, 5, 0, 0), ("C", "F", 18, 40, 0, 0, 0)
            ]
            con.executemany("""INSERT INTO links(source,target,latency_ms,bandwidth_mbps,congestion,loss_rate,failed)
                VALUES(?,?,?,?,?,?,?)""", seed_links)


def rows(query: str, args: tuple = ()) -> list[dict[str, Any]]:
    with db() as con:
        return [dict(r) for r in con.execute(query, args).fetchall()]


def graph_for(algorithm: str = "dijkstra") -> nx.Graph:
    graph = nx.Graph()
    for n in rows("SELECT id FROM nodes"):
        graph.add_node(n["id"])
    for edge in rows("SELECT * FROM links WHERE failed=0"):
        latency = float(edge["latency_ms"])
        if algorithm == "adaptive":
            # Lower weight is preferred. Congestion, loss and low bandwidth increase cost.
            weight = latency + (float(edge["congestion"]) * 0.15)
            weight += float(edge["loss_rate"]) * 0.25
            weight += 100.0 / max(float(edge["bandwidth_mbps"]), 0.1)
        else:
            weight = latency
        graph.add_edge(edge["source"], edge["target"], weight=weight, **edge)
    return graph


def find_path(source: str, destination: str, algorithm: str = "dijkstra") -> tuple[list[str], float | None]:
    if algorithm not in {"dijkstra", "adaptive", "bellman-ford"}:
        raise ValueError("Algorithm must be dijkstra, adaptive, or bellman-ford")
    graph = graph_for(algorithm)
    if source not in graph or destination not in graph:
        return [], None
    try:
        if algorithm == "bellman-ford":
            path = nx.bellman_ford_path(graph, source, destination, weight="weight")
        else:
            path = nx.shortest_path(graph, source, destination, weight="weight")
        cost = nx.path_weight(graph, path, weight="weight")
        return path, round(float(cost), 2)
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return [], None


def validate_json() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError("Request body must be a JSON object")
    return data


def error(message: str, status: int = 400):
    return jsonify({"ok": False, "error": message}), status


@app.errorhandler(ValueError)
def handle_value_error(exc):
    return error(str(exc), 400)


@app.get("/")
def home():
    return render_template("index.html")


@app.get("/api/state")
def api_state():
    nodes = rows("SELECT * FROM nodes ORDER BY id")
    links = rows("SELECT * FROM links ORDER BY id")
    history = rows("SELECT * FROM packet_runs ORDER BY id DESC LIMIT 12")
    total_runs = rows("SELECT COUNT(*) AS n FROM packet_runs")[0]["n"]
    return jsonify({"ok": True, "nodes": nodes, "links": links, "history": history, "total_runs": total_runs})


@app.post("/api/nodes")
def add_node():
    data = validate_json()
    node_id = str(data.get("id", "")).strip().upper()
    label = str(data.get("label", node_id)).strip()
    kind = str(data.get("kind", "Router")).strip()
    if not node_id or len(node_id) > 12:
        raise ValueError("Node ID is required (maximum 12 characters)")
    if not label:
        raise ValueError("Node label is required")
    with db() as con:
        try:
            con.execute("INSERT INTO nodes(id,label,kind) VALUES(?,?,?)", (node_id, label, kind))
        except sqlite3.IntegrityError:
            raise ValueError("This node ID already exists")
    return jsonify({"ok": True, "message": f"Node {node_id} added"})


@app.delete("/api/nodes/<node_id>")
def delete_node(node_id: str):
    with db() as con:
        exists = con.execute("SELECT 1 FROM nodes WHERE id=?", (node_id,)).fetchone()
        if not exists:
            return error("Node not found", 404)
        con.execute("DELETE FROM links WHERE source=? OR target=?", (node_id, node_id))
        con.execute("DELETE FROM nodes WHERE id=?", (node_id,))
    return jsonify({"ok": True, "message": f"Node {node_id} and its connected links removed"})


@app.post("/api/links")
def add_link():
    data = validate_json()
    source = str(data.get("source", "")).strip().upper()
    target = str(data.get("target", "")).strip().upper()
    latency = float(data.get("latency_ms", 5))
    bandwidth = float(data.get("bandwidth_mbps", 100))
    if not source or not target or source == target:
        raise ValueError("Choose two different existing nodes")
    if not math.isfinite(latency) or latency <= 0 or latency > 100000:
        raise ValueError("Latency must be greater than 0 and at most 100000 ms")
    if not math.isfinite(bandwidth) or bandwidth <= 0 or bandwidth > 1000000:
        raise ValueError("Bandwidth must be greater than 0 and at most 1000000 Mbps")
    with db() as con:
        node_ids = {r[0] for r in con.execute("SELECT id FROM nodes")}
        if source not in node_ids or target not in node_ids:
            raise ValueError("Both nodes must exist before creating a link")
        duplicate = con.execute(
            "SELECT 1 FROM links WHERE (source=? AND target=?) OR (source=? AND target=?)",
            (source, target, target, source)
        ).fetchone()
        if duplicate:
            raise ValueError("A link between these nodes already exists")
        con.execute("INSERT INTO links(source,target,latency_ms,bandwidth_mbps) VALUES(?,?,?,?)",
                    (source, target, latency, bandwidth))
    return jsonify({"ok": True, "message": f"Link {source} — {target} added"})


@app.delete("/api/links/<int:link_id>")
def delete_link(link_id: int):
    with db() as con:
        cur = con.execute("DELETE FROM links WHERE id=?", (link_id,))
        if cur.rowcount == 0:
            return error("Link not found", 404)
    return jsonify({"ok": True, "message": "Link deleted"})


@app.patch("/api/links/<int:link_id>")
def update_link(link_id: int):
    data = validate_json()
    allowed = {"latency_ms", "bandwidth_mbps", "congestion", "loss_rate", "failed"}
    updates = {k: data[k] for k in allowed if k in data}
    if not updates:
        raise ValueError("No supported link property provided")
    for key in ("latency_ms", "bandwidth_mbps"):
        if key in updates and (not math.isfinite(float(updates[key])) or float(updates[key]) <= 0):
            raise ValueError(f"{key} must be greater than zero")
    for key in ("congestion", "loss_rate"):
        if key in updates and not 0 <= float(updates[key]) <= 100:
            raise ValueError(f"{key} must be between 0 and 100")
    if "failed" in updates:
        updates["failed"] = 1 if bool(updates["failed"]) else 0
    fields = ",".join(f"{k}=?" for k in updates)
    values = [float(v) if k != "failed" else v for k, v in updates.items()]
    with db() as con:
        cur = con.execute(f"UPDATE links SET {fields} WHERE id=?", (*values, link_id))
        if cur.rowcount == 0:
            return error("Link not found", 404)
    return jsonify({"ok": True, "message": "Link updated"})


@app.post("/api/route")
def route_preview():
    data = validate_json()
    source = str(data.get("source", "")).strip().upper()
    destination = str(data.get("destination", "")).strip().upper()
    algorithm = str(data.get("algorithm", "dijkstra"))
    if source == destination:
        raise ValueError("Source and destination must be different")
    path, cost = find_path(source, destination, algorithm)
    return jsonify({"ok": True, "path": path, "cost": cost, "hops": max(0, len(path)-1),
                    "algorithm": algorithm, "reachable": bool(path)})


@app.post("/api/simulate")
def simulate_packets():
    data = validate_json()
    source = str(data.get("source", "")).strip().upper()
    destination = str(data.get("destination", "")).strip().upper()
    algorithm = str(data.get("algorithm", "adaptive"))
    count = int(data.get("packet_count", 20))
    size_kb = float(data.get("packet_size_kb", 10))
    if source == destination:
        raise ValueError("Source and destination must be different")
    if not 1 <= count <= 10000:
        raise ValueError("Packet count must be between 1 and 10000")
    if not math.isfinite(size_kb) or not 0.1 <= size_kb <= 10000:
        raise ValueError("Packet size must be between 0.1 and 10000 KB")
    path, route_cost = find_path(source, destination, algorithm)
    if not path:
        return error("No available route. Check link failures or topology.", 409)

    graph = graph_for(algorithm)
    delivered_delays: list[float] = []
    dropped = 0
    packet_log = []
    for packet_no in range(1, count + 1):
        delay = 0.0
        packet_dropped = False
        for u, v in zip(path, path[1:]):
            edge = graph[u][v]
            bandwidth = float(edge["bandwidth_mbps"])
            congestion = float(edge["congestion"])
            loss = float(edge["loss_rate"])
            serialization_ms = (size_kb * 8) / max(bandwidth, 0.001)  # KB to kilobits / Mbps -> ms
            queue_delay_ms = (congestion / 100.0) * float(edge["latency_ms"]) * 2.0
            delay += float(edge["latency_ms"]) + serialization_ms + queue_delay_ms
            # Reproducible simulated packet loss; no real packets are transmitted.
            drop_chance = min(0.95, (loss / 100.0) + max(0.0, congestion - 85.0) / 100.0)
            sample = ((packet_no * 37 + int(edge["id"]) * 17) % 100) / 100.0
            if sample < drop_chance:
                packet_dropped = True
                break
        if packet_dropped:
            dropped += 1
            status = "Dropped"
            packet_delay = round(delay, 2)
        else:
            delivered_delays.append(delay)
            status = "Delivered"
            packet_delay = round(delay, 2)
        packet_log.append({"packet_id": f"PKT-{packet_no:04d}", "path": path, "status": status,
                           "delay_ms": packet_delay})

    delivered = count - dropped
    avg_delay = sum(delivered_delays) / len(delivered_delays) if delivered_delays else 0.0
    # Batch duration is an estimate based on serial packet transmission and path delay.
    duration_seconds = max((count * size_kb * 8) / max(min(graph[u][v]["bandwidth_mbps"] for u, v in zip(path, path[1:])), 0.001) / 1000.0,
                            (max(delivered_delays, default=0.0) / 1000.0) * max(1, count))
    throughput = (delivered * size_kb * 8 / 1000.0) / max(duration_seconds, 0.000001)
    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    with db() as con:
        con.execute("""INSERT INTO packet_runs(created_at,source,destination,algorithm,sent,delivered,dropped,
            avg_delay_ms,throughput_mbps,packet_size_kb) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (now, source, destination, algorithm, count, delivered, dropped, avg_delay, throughput, size_kb))
    return jsonify({"ok": True, "source": source, "destination": destination, "algorithm": algorithm,
        "path": path, "route_cost": route_cost, "hops": len(path)-1, "sent": count,
        "delivered": delivered, "dropped": dropped,
        "delivery_ratio": round(delivered / count * 100, 2),
        "packet_loss": round(dropped / count * 100, 2),
        "avg_delay_ms": round(avg_delay, 2), "throughput_mbps": round(throughput, 3),
        "packets": packet_log, "note": "Simulation results are estimated; no physical network packets were transmitted."})


@app.get("/api/compare")
def compare_algorithms():
    source = request.args.get("source", "A").upper()
    destination = request.args.get("destination", "F").upper()
    results = []
    for algorithm in ("dijkstra", "adaptive", "bellman-ford"):
        path, cost = find_path(source, destination, algorithm)
        results.append({"algorithm": algorithm, "path": path, "cost": cost,
                        "hops": max(0, len(path)-1), "reachable": bool(path)})
    return jsonify({"ok": True, "results": results})


@app.get("/api/export.csv")
def export_csv():
    history = rows("SELECT * FROM packet_runs ORDER BY id DESC")
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Run ID", "Date", "Source", "Destination", "Algorithm", "Sent", "Delivered",
                     "Dropped", "Average Delay (ms)", "Throughput (Mbps)", "Packet Size (KB)"])
    for item in history:
        writer.writerow([item["id"], item["created_at"], item["source"], item["destination"],
                         item["algorithm"], item["sent"], item["delivered"], item["dropped"],
                         item["avg_delay_ms"], item["throughput_mbps"], item["packet_size_kb"]])
    response = make_response(output.getvalue())
    response.headers["Content-Type"] = "text/csv; charset=utf-8"
    response.headers["Content-Disposition"] = "attachment; filename=network_simulation_report.csv"
    return response


@app.post("/api/reset")
def reset_network():
    with db() as con:
        con.execute("DELETE FROM links")
        con.execute("DELETE FROM nodes")
        con.execute("DELETE FROM packet_runs")
        con.execute("DELETE FROM sqlite_sequence WHERE name IN ('links','packet_runs')")
    init_db()
    return jsonify({"ok": True, "message": "Network restored to the default topology; simulation history cleared"})


init_db()

if __name__ == "__main__":
    # debug=False is safer for a demo on a shared network.
    app.run(host="127.0.0.1", port=5000, debug=False)
