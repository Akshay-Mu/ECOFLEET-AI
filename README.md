# EcoFleet AI
### AI-Powered Urban Fleet Route, Fuel & Carbon Optimization System
*"Smarter Routes. Less Fuel. Greener Cities."*

EcoFleet AI is a full-stack municipal fleet management and route optimization web application focused on urban waste-collection operations. It combines OpenStreetMap road-network routing (OSRM + Nominatim), Google OR-Tools Vehicle Routing Problem (VRP) optimization, segment-level load-adjusted fuel/energy estimation, and transparent carbon-emission accounting.

---

## Key Features

- **Operations Dashboard**: Live KPI summary cards, Chart.js analytics (vehicle fuel, emissions, distance, baseline vs optimized comparisons), fleet status, and recent route plans calculated directly from SQLite.
- **Fleet Management**: Full CRUD for Diesel (`L/100 km`), Petrol (`L/100 km`), CNG (`kg/100 km`), and Electric (`kWh/100 km`) vehicles with validation and active/inactive toggling.
- **Collection Point Management**: Full CRUD, search & priority filtering, interactive Leaflet click-to-select coordinates, Nominatim address geocoding, and CSV import/export.
- **Depot Management**: Manage depot location, shift start time, Nominatim search, and interactive map pin placement.
- **Route Planning & OR-Tools Optimization**:
  - Real road-network distance/time matrices via OSRM Table API and road geometry via OSRM Route API.
  - Clearly labelled Haversine fallback mode if OSRM is unreachable.
  - Google OR-Tools CVRPTW solver enforcing capacity, max working hours, service durations, and optional time windows with configurable priorities (`balanced`, `min_distance`, `min_cost`, `min_fuel`, `min_emissions`, `min_time`) and explainability notes.
- **Interactive Route Map**: Leaflet + OpenStreetMap view with vehicle route toggles, highlighting, numbered stop popups, and baseline vs optimized switching.
- **Fuel & Carbon Calculator**: Segment-level load-adjusted fuel formula `(dist/100) × rate × (1 + α × load_ratio)`, separate tailpipe vs indirect grid electricity emissions for EVs, and editable emission factors.
- **Baseline vs Optimized Comparison & Reports**: Side-by-side comparison table, charts, printable view, CSV export, and ReportLab PDF download.

---

## Windows Quick Start

1. **Open PowerShell in the project folder**:
   ```powershell
   cd C:\Users\aksha\.gemini\antigravity\scratch\EcoFleet-AI
   ```

2. **Create and activate a virtual environment** (if not already created):
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. **Install dependencies**:
   ```powershell
   pip install -r requirements.txt
   ```

4. **Configure environment (optional)**:
   Copy `.env.example` to `.env` and adjust `SECRET_KEY` or service URLs if needed.

5. **Run the application**:
   ```powershell
   python run.py
   ```
   On first startup, EcoFleet AI automatically creates the SQLite database (`instance/ecofleet.db`), seeds the synthetic Bengaluru demonstration dataset (1 depot, 5 vehicles, 12 collection points), and generates an initial baseline + optimized route plan.

6. **Open in your browser**:
   - URL: `http://127.0.0.1:5000`
   - Demo Username: `admin`
   - Demo Password: `admin123`

   > **Security Note:** Change the `admin` password in **Settings → Account Security** and set a strong `SECRET_KEY` in `.env` before any shared or production deployment.

---

## Running Automated Tests

```powershell
.\.venv\Scripts\pytest.exe -v
```
