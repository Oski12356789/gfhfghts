import os, re, json, time, uuid, threading
from pathlib import Path
from datetime import datetime
import requests
from flask import Flask, request, jsonify, render_template, Response, stream_with_context, send_file, abort

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
CHATS = DATA / "chats"
PROJECTS = DATA / "OSKI_AI_PROJECTS"
for p in (CHATS, PROJECTS): p.mkdir(parents=True, exist_ok=True)

MODEL = os.getenv("OSKI_MODEL", "qwen3:1.7b")
OLLAMA = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
PASSWORD = os.getenv("OSKI_PASSWORD", "")
NUM_CTX, NUM_PREDICT = 4096, 4096
SYSTEM_PROMPT = """Jesteś OSKI AI — lokalnym asystentem programistycznym.
Tworzysz kompletne, działające projekty i odpowiadasz po polsku.
Gdy użytkownik prosi o stworzenie projektu, zwróć każdy plik w osobnym bloku:
<file path="Nazwa_Projektu/main.py">
pełna zawartość pliku
</file>
Pierwszy element ścieżki każdego pliku musi być nazwą projektu.
Nie pomijaj istotnych plików, nie używaj TODO ani tekstu zastępczego.
Nie twórz poleceń do modyfikowania systemu ani nie uruchamiaj poleceń.
Jeśli użytkownik zadaje zwykłe pytanie, odpowiedz normalnie."""
app = Flask(__name__)

def authorized():
    if not PASSWORD:
        return True
    return request.headers.get("X-OSKI-PASSWORD", "") == PASSWORD

def guard():
    if not authorized():
        abort(401, "Nieprawidłowe hasło OSKI AI.")

@app.before_request
def protect_api():
    if request.path.startswith("/api/"):
        guard()

def ollama_ok():
    try:
        r = requests.get(OLLAMA + "/api/tags", timeout=4)
        r.raise_for_status()
        names = [m.get("name", "") for m in r.json().get("models", [])]
        return any(n == MODEL or n.startswith(MODEL + ":") for n in names)
    except Exception:
        return False

@app.get("/")
def index():
    return render_template("index.html", model=MODEL, password_required=bool(PASSWORD))

@app.get("/api/status")
def status():
    try:
        tags = requests.get(OLLAMA + "/api/tags", timeout=4).json().get("models", [])
        installed = any(m.get("name", "") == MODEL or m.get("name", "").startswith(MODEL + ":") for m in tags)
        running = False
        try:
            ps = requests.get(OLLAMA + "/api/ps", timeout=3).json().get("models", [])
            running = any(m.get("name", "").startswith(MODEL) for m in ps)
        except Exception:
            pass
        return jsonify(ok=True, installed=installed, running=running, model=MODEL)
    except Exception as e:
        return jsonify(ok=False, error=str(e), installed=False, running=False, model=MODEL)

@app.post("/api/start")
def start_model():
    try:
        r = requests.post(OLLAMA + "/api/generate", json={
            "model": MODEL, "prompt": "Odpowiedz jednym słowem: gotowy.",
            "stream": False, "keep_alive": "30m",
            "options": {"num_ctx": 512, "num_predict": 4}
        }, timeout=(5, 240))
        r.raise_for_status()
        return jsonify(ok=True, message="Model został załadowany.")
    except Exception as e:
        return jsonify(ok=False, error=str(e)), 502

@app.post("/api/stop")
def stop_model():
    try:
        r = requests.post(OLLAMA + "/api/generate", json={
            "model": MODEL, "prompt": "", "stream": False, "keep_alive": 0
        }, timeout=20)
        r.raise_for_status()
        return jsonify(ok=True, message="Model został wyładowany z pamięci. Usługa Ollama nadal działa.")
    except Exception as e:
        return jsonify(ok=False, error=str(e)), 502

@app.get("/api/chats")
def list_chats():
    items = []
    for p in CHATS.glob("*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            items.append({"id": d["id"], "title": d.get("title", "Nowa rozmowa"), "updated": d.get("updated", "")})
        except Exception:
            continue
    items.sort(key=lambda x: x["updated"], reverse=True)
    return jsonify(items)

@app.get("/api/chats/<chat_id>")
def get_chat(chat_id):
    p = CHATS / (chat_id + ".json")
    if not p.is_file() or p.parent != CHATS: abort(404)
    return jsonify(json.loads(p.read_text(encoding="utf-8")))

def save_chat(chat_id, title, messages):
    record = {"id": chat_id, "title": title, "updated": datetime.now().isoformat(timespec="seconds"),
              "model": MODEL, "messages": messages}
    (CHATS / (chat_id + ".json")).write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")

def make_title(prompt, answer):
    try:
        r = requests.post(OLLAMA + "/api/chat", json={
            "model": MODEL, "stream": False, "think": False,
            "messages": [{"role":"user","content":
                "Nadaj rozmowie krótki tytuł po polsku, 2-5 słów, bez wyjaśnień.\n"
                + prompt[:700] + "\nOdpowiedź AI: " + answer[:300]}],
            "options": {"num_ctx": 1024, "num_predict": 32, "temperature": 0.2}
        }, timeout=(5, 90))
        r.raise_for_status()
        title = r.json().get("message", {}).get("content", "").strip().splitlines()[0]
        title = re.sub(r'^(tytuł|nazwa)\s*:\s*', '', title, flags=re.I).strip(" \"'`.,:;#-*•")
        return re.sub(r"\s+", " ", title)[:48] or "Nowa rozmowa"
    except Exception:
        words = re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż0-9]+", prompt)
        return " ".join(words[:5]).capitalize() or "Spokojna rozmowa"

def save_project_files(answer):
    blocks = re.findall(r'<file\s+path="([^"]+)"\s*>(.*?)</file\s*>', answer, re.S | re.I)
    if not blocks: return None, []
    first = blocks[0][0].replace("\\", "/").strip("/")
    project_name = first.split("/")[0]
    project_name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", project_name).strip(" ._") or "Nowy_Projekt"
    target_dir = PROJECTS / project_name
    i = 2
    while target_dir.exists():
        target_dir = PROJECTS / f"{project_name}_{i}"; i += 1
    target_dir.mkdir(parents=True)
    created = []
    for raw, content in blocks:
        parts = raw.replace("\\", "/").strip("/").split("/")
        if parts and parts[0].lower() == project_name.lower(): parts = parts[1:]
        if not parts or any(x in ("", ".", "..") for x in parts): continue
        if any(re.search(r'[<>:"|?*\x00-\x1f]', x) for x in parts): continue
        dest = (target_dir / Path(*parts)).resolve()
        if target_dir.resolve() not in dest.parents: continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists(): continue
        dest.write_text(content, encoding="utf-8")
        created.append("/".join(parts))
    return target_dir if created else None, created

@app.get("/api/projects")
def projects():
    return jsonify([{"name": p.name, "updated": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds")}
                    for p in sorted(PROJECTS.iterdir(), key=lambda x:x.stat().st_mtime, reverse=True) if p.is_dir()])

@app.get("/api/projects/<name>.zip")
def project_zip(name):
    safe = re.sub(r'[^A-Za-z0-9_. -]', '_', name)
    folder = (PROJECTS / safe).resolve()
    if PROJECTS.resolve() not in folder.parents or not folder.is_dir(): abort(404)
    import io, zipfile
    mem = io.BytesIO()
    with zipfile.ZipFile(mem, "w", zipfile.ZIP_DEFLATED) as z:
        for f in folder.rglob("*"):
            if f.is_file(): z.write(f, f.relative_to(folder.parent))
    mem.seek(0)
    return send_file(mem, as_attachment=True, download_name=safe + ".zip", mimetype="application/zip")

@app.post("/api/chat")
def chat():
    data = request.get_json(force=True)
    prompt = str(data.get("prompt", "")).strip()
    if not prompt: return jsonify(error="Wpisz wiadomość."), 400
    chat_id = str(data.get("chat_id") or uuid.uuid4().hex)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", chat_id): return jsonify(error="Nieprawidłowe ID rozmowy."), 400
    messages = data.get("messages", [])
    if not isinstance(messages, list): messages = []
    # Zachowujemy tylko poprawne role i tekst, tak jak w oryginalnym OSKI AI.
    clean = [{"role": m["role"], "content": str(m["content"])} for m in messages[-80:]
             if isinstance(m, dict) and m.get("role") in ("user", "assistant") and "content" in m]
    first = not any(m["role"] == "user" for m in clean)
    clean.append({"role":"user", "content":prompt})
    title = str(data.get("title") or "Nowa rozmowa")
    def generate():
        answer_parts = []
        start = time.monotonic()
        try:
            with requests.post(OLLAMA + "/api/chat", json={
                "model": MODEL, "messages": [{"role":"system","content":SYSTEM_PROMPT}] + clean,
                "stream": True, "think": False,
                "options": {"num_ctx": NUM_CTX, "num_predict": NUM_PREDICT, "temperature": 0.2}
            }, stream=True, timeout=(15, 1800)) as r:
                r.raise_for_status()
                for line in r.iter_lines(chunk_size=1):
                    if not line: continue
                    try: packet = json.loads(line.decode("utf-8"))
                    except Exception: continue
                    chunk = packet.get("message", {}).get("content", "")
                    if chunk:
                        answer_parts.append(chunk)
                        yield "data: " + json.dumps({"chunk":chunk}, ensure_ascii=False) + "\n\n"
                    if packet.get("done"): break
            answer = "".join(answer_parts).strip()
            if not answer: raise RuntimeError("Ollama nie zwróciła tekstu.")
            if first: title = make_title(prompt, answer)
            new_messages = clean + [{"role":"assistant","content":answer}]
            save_chat(chat_id, title, new_messages)
            project_dir, created = save_project_files(answer)
            yield "data: " + json.dumps({"done":True, "chat_id":chat_id, "title":title,
                "elapsed":round(time.monotonic()-start,1), "project":project_dir.name if project_dir else None,
                "files":created}, ensure_ascii=False) + "\n\n"
        except Exception as e:
            yield "data: " + json.dumps({"error":str(e)}, ensure_ascii=False) + "\n\n"
    return Response(stream_with_context(generate()), mimetype="text/event-stream",
                    headers={"Cache-Control":"no-cache", "X-Accel-Buffering":"no"})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8000")), threaded=True)
