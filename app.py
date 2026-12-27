"""
app.py - Website Navigation Analyzer server.
Start with:  python app.py   then open http://localhost:8000
"""
import csv
import io
import json
import re
import threading
import time
import traceback
import uuid
import webbrowser
import zipfile
from pathlib import Path

import pandas as pd
import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

import llm
import stats
from measure import measure_site

BASE = Path(__file__).parent
RESULTS = BASE / "results"
RESULTS.mkdir(exist_ok=True)

app = FastAPI(title="Website Navigation Analyzer")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
app.mount("/files", StaticFiles(directory=RESULTS), name="files")

JOBS: dict = {}
import os
PUBLIC = os.environ.get("PUBLIC_MODE") == "1"          # set on the cloud server
MAX_SITES = int(os.environ.get("MAX_SITES", "10" if PUBLIC else "1000"))
LOCK = threading.Lock()


def safe(code: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", code)[:60] or "site"


def parse_text(text: str):
    """Each line: url  or  code, country, url  (comma, semicolon or tab separated)."""
    sites = []
    for i, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in re.split(r"[,;\t]", line) if p.strip()]
        url = next((p for p in parts if p.startswith("http") or "." in p and " " not in p and not p.startswith(("PK-", "DE-"))), parts[-1])
        rest = [p for p in parts if p != url]
        code = rest[0] if rest else f"SITE-{i:02d}"
        country = rest[1] if len(rest) > 1 else "Unknown"
        if not url.startswith("http"):
            url = "https://" + url
        sites.append({"code": code, "country": country, "url": url})
    return sites


def parse_csv(raw: bytes):
    text = raw.decode("utf-8-sig", errors="replace")
    dialect = csv.Sniffer().sniff(text.splitlines()[0]) if text.strip() else csv.excel
    rows = list(csv.DictReader(io.StringIO(text), dialect=dialect))
    sites = []
    for r in rows:
        r = {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}
        if not r.get("url"):
            continue
        url = r["url"] if r["url"].startswith("http") else "https://" + r["url"]
        sites.append({"code": r.get("code") or f"SITE-{len(sites)+1:02d}", "country": r.get("country") or "Unknown", "url": url})
    return sites


def run_job(job_id: str):
    job = JOBS[job_id]
    job_dir = RESULTS / job_id
    for i, site in enumerate(job["sites"]):
        with LOCK:
            job["current"] = f"{site['code']} ({site['url']})"
            job["site_started"] = time.time()
            job.setdefault("started", time.time())
        try:
            row = measure_site(site["code"], site["country"], site["url"], job_dir / safe(site["code"]))
        except Exception as e:  # noqa: BLE001
            row = {**site, "status": "failed", "error": str(e).splitlines()[0][:300]}
            (job_dir / safe(site["code"])).mkdir(parents=True, exist_ok=True)
            (job_dir / safe(site["code"]) / "log.txt").write_text(traceback.format_exc(), encoding="utf-8")
        models = job.get("ai_models") or []
        if models:
            site_dir = job_dir / safe(site["code"])
            with LOCK:
                job["current"] = f"{site['code']}: asking {', '.join(llm.PROVIDERS[m]['label'] for m in models)}"
            def ailog(msg, f=site_dir / "log.txt"):
                with open(f, "a", encoding="utf-8") as fh:
                    fh.write(time.strftime("%H:%M:%S ") + msg + "\n")
            try:
                row["ai"] = llm.ask_all(site_dir, models, ailog) if row.get("status") == "ok" else {}
            except Exception as e:  # noqa: BLE001
                row["ai"] = {m: {"error": str(e)[:200]} for m in models}
        row["folder"] = f"{job_id}/{safe(site['code'])}"
        with LOCK:
            job["rows"].append(row)
            job["done"] = i + 1
            job.setdefault("durations", []).append(round(time.time() - job["site_started"], 1))
    flat(job["rows"]).to_csv(job_dir / "results.csv", index=False)
    with LOCK:
        job["status"] = "finished"
        job["current"] = ""
    (job_dir / "job.json").write_text(json.dumps(job, indent=2, default=str), encoding="utf-8")


@app.get("/", response_class=HTMLResponse)
def index():
    return (BASE / "static" / "index.html").read_text(encoding="utf-8")


@app.post("/api/jobs")
async def create_job(urls: str = Form(""), ai_models: str = Form(""), file: UploadFile | None = File(None)):
    sites = parse_text(urls)
    if file is not None and file.filename:
        sites += parse_csv(await file.read())
    if not sites:
        raise HTTPException(400, "Please enter at least one URL or upload a CSV file.")
    if len(sites) > MAX_SITES:
        raise HTTPException(400, f"The online version analyzes at most {MAX_SITES} websites per run. Run the tool on your own computer for more.")
    seen, unique = set(), []
    for s in sites:
        while s["code"] in seen:
            s["code"] += "_2"
        seen.add(s["code"]); unique.append(s)
    job_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    (RESULTS / job_id).mkdir()
    JOBS[job_id] = {"id": job_id, "sites": unique, "rows": [], "done": 0, "total": len(unique), "status": "running", "current": "",
                    "ai_models": [m for m in ai_models.split(",") if m in llm.PROVIDERS]}
    threading.Thread(target=run_job, args=(job_id,), daemon=True).start()
    return {"job_id": job_id, "total": len(unique)}


def flat(rows):
    """Rows as a table; AI answers become columns like AI_Claude_M2_menu_items."""
    out = []
    for r in rows:
        r = dict(r)
        for m, ans in (r.pop("ai", None) or {}).items():
            lab = llm.PROVIDERS.get(m, {}).get("label", m)
            if "error" in ans:
                r[f"AI_{lab}_error"] = ans["error"]
            for k in llm.LLM_MEASURES + ["comment"]:
                if k in ans:
                    r[f"AI_{lab}_{k}"] = ans[k]
        out.append(r)
    return pd.DataFrame(out)


@app.get("/api/ai/status")
def ai_status():
    return {**llm.status(), "_public": PUBLIC}


@app.post("/api/ai/keys")
async def ai_keys(OPENAI_API_KEY: str = Form(""), ANTHROPIC_API_KEY: str = Form(""), GEMINI_API_KEY: str = Form("")):
    if PUBLIC:
        raise HTTPException(403, "On the online version, API keys are set by the owner as server secrets.")
    llm.save_keys({"OPENAI_API_KEY": OPENAI_API_KEY, "ANTHROPIC_API_KEY": ANTHROPIC_API_KEY, "GEMINI_API_KEY": GEMINI_API_KEY})
    return llm.status()


def load_job(job_id: str):
    if job_id in JOBS:
        return JOBS[job_id]
    f = RESULTS / job_id / "job.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    raise HTTPException(404, "Job not found")


@app.get("/api/jobs")
def list_jobs():
    out = []
    for d in sorted(RESULTS.iterdir(), reverse=True):
        if (d / "job.json").exists():
            j = json.loads((d / "job.json").read_text(encoding="utf-8"))
            out.append({"id": j["id"], "total": j["total"], "status": j["status"]})
    return out


STEPS = [
    ("open", "Open website", ["page loaded"]),
    ("cookie", "Cookie banner", ["cookie banner"]),
    ("shot", "First-screen screenshot", ["first-screen screenshot"]),
    ("m2", "Menu items (M2)", ["M2:"]),
    ("m3", "Search (M3)", ["M3:"]),
    ("m5", "Headlines (M5)", ["M5:"]),
    ("m6", "Page length (M6)", ["M6:", "full-page screenshot"]),
    ("m1", "Menu depth (M1)", ["M1:", "article links"]),
    ("m4", "Articles: breadcrumbs and trust cues (M4, M7)", ["article ", "M4:"]),
    ("ai", "AI comparison", ["AI "]),
    ("done", "Finished", []),
]


def site_progress(job):
    """Steps of the website that is being analyzed now, read from its log."""
    if job.get("status") != "running" or job["done"] >= job["total"]:
        return None
    site = job["sites"][job["done"]]
    f = RESULTS / job["id"] / safe(site["code"]) / "log.txt"
    lines = f.read_text(encoding="utf-8", errors="replace").splitlines() if f.exists() else []
    steps = [st for st in STEPS if st[0] != "ai" or job.get("ai_models")]
    reached = -1
    for i, (_, _, keys) in enumerate(steps):
        if any(k in ln for ln in lines for k in keys):
            reached = i
    if "asking" in job.get("current", ""):
        reached = max(reached, len(steps) - 3)
    out = []
    for i, (key, label, _) in enumerate(steps[:-1]):
        out.append({"key": key, "label": label,
                    "state": "done" if i <= reached else ("current" if i == reached + 1 else "waiting")})
    tail = [ln.split(" ", 1)[-1].strip()[:140] for ln in lines[-4:]]
    return {"code": site["code"], "url": site["url"], "country": site["country"], "steps": out,
            "log": tail, "elapsed": round(time.time() - job.get("site_started", time.time()))}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    with LOCK:
        j = load_job(job_id)
        data = {k: j[k] for k in ("id", "done", "total", "status", "current")}
        data["sites"] = [{"code": x["code"], "url": x["url"], "country": x["country"]} for x in j["sites"]]
        data["durations"] = j.get("durations", [])
        data["elapsed_total"] = round(time.time() - j["started"]) if j.get("started") and j["status"] == "running" else None
        data["now"] = site_progress(j)
        data["rows"] = list(j["rows"])
        data["ai_models"] = j.get("ai_models", [])
    if data["rows"] and data["ai_models"]:
        data["ai"] = stats.compare_llm(data["rows"], data["ai_models"],
                                       {m: llm.PROVIDERS[m]["label"] for m in data["ai_models"]})
    if data["rows"]:
        data["stats"] = stats.compare(pd.DataFrame(data["rows"]))
    return json.loads(json.dumps(data, default=lambda o: None if o != o else str(o)))


@app.get("/api/jobs/{job_id}/log/{code}", response_class=HTMLResponse)
def job_log(job_id: str, code: str):
    f = RESULTS / job_id / safe(code) / "log.txt"
    if not f.exists():
        raise HTTPException(404)
    return "<pre style='font:13px monospace;white-space:pre-wrap'>" + f.read_text(encoding="utf-8").replace("<", "&lt;") + "</pre>"


@app.get("/api/jobs/{job_id}/export/{fmt}")
def export(job_id: str, fmt: str):
    j = load_job(job_id)
    df = flat(j["rows"])
    if fmt == "csv":
        return StreamingResponse(io.BytesIO(df.to_csv(index=False).encode("utf-8-sig")), media_type="text/csv",
                                 headers={"Content-Disposition": f"attachment; filename=navigation_results_{job_id}.csv"})
    if fmt == "xlsx":
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as xw:
            df.to_excel(xw, sheet_name="Results", index=False)
            st = stats.compare(df) if len(df) else {"numeric": [], "countries": []}
            rows = []
            for e in st["numeric"]:
                r = {"Measure": e["label"]}
                for c in st["countries"]:
                    g = e["groups"].get(c, {})
                    r[f"{c} mean"] = g.get("mean"); r[f"{c} median"] = g.get("median"); r[f"{c} n"] = g.get("n")
                r.update({"U": e["U"], "p": e["p"], "r": e["r"], "Note": e["note"]})
                rows.append(r)
            pd.DataFrame(rows).to_excel(xw, sheet_name="Country comparison", index=False)
            if j.get("ai_models"):
                ai = stats.compare_llm(j["rows"], j["ai_models"], {m: llm.PROVIDERS[m]["label"] for m in j["ai_models"]})
                arows = []
                for e in ai["measures"]:
                    r = {"Measure": e["label"], "Tolerance": e["tolerance"]}
                    for m in ai["models"]:
                        x = e["models"][m]; lab = ai["labels"][m]
                        r[f"{lab} agreement %"] = x["pct"]; r[f"{lab} n"] = x["n"]
                        r[f"{lab} mean abs. diff"] = x.get("mad"); r[f"{lab} kappa"] = x.get("kappa")
                    r["All AIs agree %"] = e.get("ai_vs_ai_pct")
                    arows.append(r)
                pd.DataFrame(arows).to_excel(xw, sheet_name="AI vs measurement", index=False)
                crow = []
                for src, lst in ai["countries"].items():
                    for e in lst:
                        crow.append({"Source": ai["labels"].get(src, "Measured (rules)"), "Measure": e["label"], "p": e["p"], "r": e["r"],
                                     **{f"{c} median": v for c, v in e["medians"].items()}})
                pd.DataFrame(crow).to_excel(xw, sheet_name="Country result per source", index=False)
        buf.seek(0)
        return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                 headers={"Content-Disposition": f"attachment; filename=navigation_results_{job_id}.xlsx"})
    if fmt == "zip":
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for f in (RESULTS / job_id).rglob("*"):
                if f.suffix.lower() in (".png", ".txt") or f.name == "ai_answers.json":
                    z.write(f, f.relative_to(RESULTS / job_id))
        buf.seek(0)
        return StreamingResponse(buf, media_type="application/zip",
                                 headers={"Content-Disposition": f"attachment; filename=screenshots_{job_id}.zip"})
    raise HTTPException(400, "Unknown format")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    if PUBLIC:
        uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")
    else:
        threading.Timer(1.5, lambda: webbrowser.open(f"http://localhost:{port}")).start()
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
