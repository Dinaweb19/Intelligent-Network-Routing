# Intelligent Network Routing Simulator

A Flask + NetworkX + SQLite educational network simulator. It supports dynamic topology, shortest-path routing, adaptive routing, simulated packet batches, link congestion/failure controls, algorithm comparison, metrics, and CSV export.

> This is a software simulation. It does not transmit real network packets or control physical routers.

## Requirements
- Python 3.10 or newer
- Internet connection for the first install (to download Python packages)

## Run on Windows
1. Extract this ZIP file.
2. Open the extracted `IntelligentNetworkRouting_Pro` folder in VS Code.
3. Open Terminal in that folder. Confirm `app.py` is visible when you run `dir`.
4. Run:

   ```powershell
   python -m pip install -r requirements.txt
   python app.py
   ```

5. Open `http://127.0.0.1:5000` in Chrome.
6. Stop the server with `Ctrl + C` in the terminal.

If `python` is not recognized, try `py -m pip install -r requirements.txt` and `py app.py`.

## Main features
- Default campus-style topology with six routers/endpoints.
- Add/remove routers and links dynamically.
- Edit link latency, bandwidth, congestion and packet-loss percentage.
- Disable/restore a link to simulate failure and recovery.
- Dijkstra, Bellman-Ford and congestion-aware adaptive routing.
- Simulate 1–10,000 packets with configurable packet size.
- Estimate delivery ratio, packet loss, average delay and throughput.
- Compare routing algorithms and export run history to CSV.
- SQLite stores topology and run history in `network_simulator.db`.

## Adaptive route cost
For each active link:

`weight = latency_ms + 0.15 × congestion + 0.25 × loss_rate + 100 / bandwidth_mbps`

Lower weight is preferred. Dijkstra and Bellman-Ford use latency as their link weight. All values are simplified teaching-model estimates, not calibrated production-network measurements.

## Demo suggestion
1. Preview a route from A to F with Dijkstra.
2. Preview the same route with Adaptive routing.
3. Set congestion on one link to 95% and compare routes again.
4. Disable a link, then preview a route to show failover to another available path.
5. Restore the link.
6. Simulate 100 packets and show the performance cards and packet log.
7. Add a node and link to demonstrate dynamic topology.
8. Export the CSV report.

## Project structure
- `app.py` — Flask routes, routing algorithms, simulation and SQLite operations.
- `templates/index.html` — dashboard layout.
- `static/style.css` — responsive styling.
- `static/script.js` — browser-side rendering and API calls.
- `requirements.txt` — Python dependencies.
- `network_simulator.db` — created automatically on first run.
