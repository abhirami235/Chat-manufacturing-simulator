# Chat Manufacturing Simulator

A chat-first manufacturing simulation app. Instead of manual drag-and-drop modeling, users describe the process in natural language and the bot:

1. Extracts stations, cycle times, staffing, arrival rate, and simulation horizon.
2. Asks follow-up questions if inputs are incomplete.
3. Runs a discrete-event simulation and returns throughput, cycle time, WIP, bottleneck, and station KPIs.

## Features

- Natural-language process parsing (`Cutting 2 min -> Welding 4 min with 2 operators ...`)
- Follow-up question loop for missing data
- Graceful fallback for non-technical users: if they reply `not sure`, the app estimates missing values and still runs simulation
- Process diagram output showing stage flow, cycle times, machines, and bottleneck highlight
- Visual simulation output: throughput and WIP trend charts plus stage utilization bars
- After baseline simulation, bot asks `yes/no` to run an improved-process simulation comparison
- Real-world scenario benchmark layer (high-volume, job-shop, batch-thermal, general discrete)
- Gap-to-target improvement plan generated from benchmark comparison
- Multi-replication simulation output with uncertainty band (P10/P90)
- Bottleneck detection and improvement recommendations
- Auto what-if analysis (+1 server at bottleneck) with estimated throughput uplift
- Simple web chat UI

## Tech Stack

- FastAPI backend
- Rule-based process parser
- Discrete-event simulator (serial line)
- Static HTML/CSS/JS frontend

## Run Locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000`

## Example Prompt

```text
Cutting 2 min -> Welding 4 min with 2 operators -> Painting 3 min.
Parts arrive every 1.5 min.
Simulate for 8 hours with 30 runs.
```

## API

### `POST /api/chat`

Request:

```json
{
  "session_id": "demo-session",
  "message": "Cutting 2 min -> Welding 4 min. Parts arrive every 2 min. Simulate for 8 hours."
}
```

Response includes:

- `reply`: chatbot text response
- `needs_followup`: whether more inputs are needed
- `followup_question`: next question if needed
- `extracted_process`: structured model captured so far
- `simulation`: full simulation summary when available

## Run Tests

```bash
pytest -q
```

## Notes and Next Enhancements

- Current model assumes a serial flow line.
- Benchmark ranges are real-world baseline targets; for production deployment, calibrate with your own plant history (downtime, quality, shift patterns).
- Next upgrades for production use:
  - Branching/rework routes
  - Downtime and maintenance windows
  - Shift calendars and labor constraints
  - Cost and energy KPIs
  - LLM-backed semantic parser for wider language coverage
