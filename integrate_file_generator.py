from pathlib import Path

path = Path(__file__).with_name("app.py")
source = path.read_text(encoding="utf-8")
original = source

def replace_once(old, new, label):
    global source
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"Przerwano: fragment '{label}' znaleziono {count} razy (oczekiwano 1). app.py nie został zmieniony.")
    source = source.replace(old, new, 1)

replace_once(
    "from file_generator import file_generator\n",
    "from file_generator import file_generator, save_generated_file\nimport json\n",
    "import generatora"
)

replace_once(
"""function addMessage(text,who,sources=[]){
 const div=document.createElement("div");
 div.className="msg "+who;
 div.textContent=text;
 if(sources.length){""",
"""function addMessage(text,who,sources=[]){
 const div=document.createElement("div");
 div.className="msg "+who;
 let displayText=text;
 const generatedFiles=[];
 if(who==="halina"){
  displayText=displayText.replace(/\\[\\[HALINA_FILE:([^\\]\\r\\n]+)\\]\\]/g,(marker,name)=>{
   generatedFiles.push(name);
   return "";
  }).trim();
 }
 div.textContent=displayText;
 generatedFiles.forEach(name=>{
  const link=document.createElement("a");
  link.href="/api/files/download/"+encodeURIComponent(name);
  link.download=name;
  link.textContent="Pobierz plik: "+name;
  link.style.display="inline-block";
  link.style.marginTop="10px";
  link.style.padding="8px 12px";
  link.style.borderRadius="8px";
  link.style.background="#2563eb";
  link.style.color="#ffffff";
  link.style.textDecoration="none";
  div.appendChild(link);
 });
 if(sources.length){""",
    "renderowanie wiadomości"
)

replace_once(
"""    sources = []
    web_context = ""

    url_match = re.search(r"https?://[^\\s]+", last_user)

    try:
        if url_match:""",
"""    generation_request = bool(re.search(
        r"\\b(utw[oó]rz|stw[oó]rz|wygeneruj|zapisz|zrob|zrób)\\b.{0,70}\\b(plik|projekt|stron[eę]|aplikacj[eę])\\b|"
        r"\\b(create|generate|make)\\b.{0,70}\\b(file|project|website|app)\\b",
        last_user,
        re.IGNORECASE | re.DOTALL
    ))
    if generation_request:
        with connect() as db:
            permission = db.execute(
                "SELECT active, can_program FROM users WHERE id=?",
                (user_id,)
            ).fetchone()
        if not permission or not permission["active"]:
            return jsonify(error="Konto jest nieaktywne"), 403
        if not permission["can_program"]:
            return jsonify(error="Nie masz uprawnień do generatora plików. Poproś administratora o dostęp."), 403

    sources = []
    web_context = ""

    url_match = None if generation_request else re.search(r"https?://[^\\s]+", last_user)

    try:
        if generation_request:
            web_context = ""
        elif url_match:""",
    "tryb generowania i wyłączenie wyszukiwarki"
)

replace_once(
"""    safe_messages = [{"role": "system", "content": SYSTEM_PROMPT}]""",
"""    generation_prompt = (
        "\\\\n\\\\nTRYB GENEROWANIA PLIKÓW. Zwróć WYŁĄCZNIE poprawny JSON, bez Markdown i bez ```."
        " Dla pojedynczego pliku użyj schematu: "
        '{"kind":"file","filename":"nazwa.py","content":"pełna zawartość pliku"}. '
        " Dla projektu wieloplikowego użyj schematu: "
        '{"kind":"zip","filename":"projekt.zip","files":[{"path":"main.py","content":"..."},{"path":"index.html","content":"..."}]}. '
        " Dozwolone rozszerzenia: .py, .html, .css, .js. ZIP może zawierać tylko te typy. "
        "Wygeneruj kompletną, użyteczną zawartość zgodną z prośbą. Nie dodawaj tekstu poza JSON. "
        "Wygenerowany kod nie będzie automatycznie uruchamiany."
    ) if generation_request else ""
    safe_messages = [{
        "role": "system",
        "content": SYSTEM_PROMPT + generation_prompt
    }]""",
    "prompt JSON"
)

replace_once(
"""                "options": {"num_predict": 512, "num_ctx": 4096}""",
"""                "options": {"num_predict": 4096 if generation_request else 512, "num_ctx": 4096}""",
    "limit tokenów"
)

replace_once(
"""        answer = result.json()["message"]["content"]
        with connect() as db:""",
"""        answer = result.json()["message"]["content"]
        generated_files = []
        if generation_request:
            try:
                raw_answer = answer.strip()
                raw_answer = re.sub(r"^```(?:json)?\\s*|\\s*```$", "", raw_answer, flags=re.IGNORECASE)
                first = raw_answer.find("{")
                last = raw_answer.rfind("}")
                if first < 0 or last <= first:
                    raise ValueError("Qwen nie zwrócił poprawnego JSON.")
                spec = json.loads(raw_answer[first:last + 1])
                saved = save_generated_file(user_id, spec)
                generated_files.append(saved)
                answer = "Gotowe! Utworzyłem plik: " + saved["filename"] + "\\n[[HALINA_FILE:" + saved["filename"] + "]]"
            except (ValueError, json.JSONDecodeError) as error:
                print("FILE GENERATION ERROR:", repr(error), flush=True)
                return jsonify(error="Nie udało się utworzyć pliku. Model zwrócił niepoprawne dane lub przekroczył limit. Spróbuj poprosić o mniejszy plik."), 502
        with connect() as db:""",
    "zapis wygenerowanego pliku"
)

replace_once(
    "return jsonify(answer=answer, sources=sources, chat_id=chat_id)",
    "return jsonify(answer=answer, sources=sources, chat_id=chat_id, files=generated_files)",
    "odpowiedź API"
)

if source == original:
    raise SystemExit("Brak zmian. app.py pozostał bez zmian.")

path.write_text(source, encoding="utf-8")
print("Integracja generatora została wprowadzona do app.py.")
