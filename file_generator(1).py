from __future__ import annotations

import os
import re
import zipfile
from pathlib import Path, PurePosixPath

from flask import Blueprint, abort, jsonify, request, send_file, session
from auth_db import connect

file_generator = Blueprint("file_generator", __name__)

BASE_DIR = Path(__file__).with_name("generated_files")
ALLOWED_EXTENSIONS = {".py", ".html", ".css", ".js", ".zip"}
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_ZIP_FILES = 30
MAX_ZIP_BYTES = 8 * 1024 * 1024


def _current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None, (jsonify(error="Zaloguj się"), 401)

    with connect() as db:
        row = db.execute(
            "SELECT id, active, can_program FROM users WHERE id=?",
            (user_id,),
        ).fetchone()

    if not row or not row["active"]:
        return None, (jsonify(error="Konto jest nieaktywne"), 403)
    if not row["can_program"]:
        return None, (jsonify(error="Brak uprawnień do generatora plików"), 403)

    return int(user_id), None


def _safe_filename(name: str) -> str:
    if not isinstance(name, str) or not name or len(name) > 120:
        raise ValueError("Nieprawidłowa nazwa pliku")
    if name in {".", ".."} or "/" in name or "\\" in name or "\x00" in name:
        raise ValueError("Nazwa pliku może zawierać tylko nazwę, bez ścieżki")
    if not re.fullmatch(r"[A-Za-z0-9ąćęłńóśźżĄĆĘŁŃÓŚŹŻ._ -]+", name):
        raise ValueError("Nazwa zawiera niedozwolone znaki")
    suffix = Path(name).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise ValueError("Dozwolone rozszerzenia: .py, .html, .css, .js, .zip")
    return name


def _user_dir(user_id: int) -> Path:
    root = BASE_DIR.resolve()
    folder = (root / str(user_id)).resolve()
    if folder.parent != root:
        raise ValueError("Nieprawidłowy katalog użytkownika")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(folder, 0o700)
    except OSError:
        pass
    return folder


def _safe_zip_path(name: str) -> str:
    if not isinstance(name, str) or not name or len(name) > 180:
        raise ValueError("Nieprawidłowa ścieżka w ZIP")
    if "\\" in name or "\x00" in name:
        raise ValueError("Nieprawidłowa ścieżka w ZIP")
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise ValueError("Ścieżka ZIP nie może wychodzić poza katalog projektu")
    if not re.fullmatch(r"[A-Za-z0-9ąćęłńóśźżĄĆĘŁŃÓŚŹŻ._ /-]+", name):
        raise ValueError("Ścieżka ZIP zawiera niedozwolone znaki")
    if path.suffix.lower() not in ALLOWED_EXTENSIONS - {".zip"}:
        raise ValueError("W ZIP dozwolone są pliki .py, .html, .css i .js")
    return str(path)


def save_generated_file(user_id: int, spec: dict) -> dict:
    """Save a validated file/ZIP for a user. Does not execute generated code."""
    if not isinstance(spec, dict):
        raise ValueError("Odpowiedź generatora nie jest obiektem JSON")

    kind = spec.get("kind", "file")
    filename = _safe_filename(spec.get("filename"))
    folder = _user_dir(int(user_id))

    if kind == "file":
        content = spec.get("content")
        if not isinstance(content, str):
            raise ValueError("Generator nie zwrócił tekstowej zawartości pliku")
        if Path(filename).suffix.lower() == ".zip":
            raise ValueError("Dla ZIP użyj kind='zip' i pola files")
        raw = content.encode("utf-8")
        if len(raw) > MAX_FILE_BYTES:
            raise ValueError("Plik przekracza limit 2 MB")
        target = (folder / filename).resolve()
        if target.parent != folder.resolve():
            raise ValueError("Nieprawidłowa ścieżka pliku")
        target.write_bytes(raw)

    elif kind == "zip":
        if Path(filename).suffix.lower() != ".zip":
            raise ValueError("Archiwum musi mieć rozszerzenie .zip")
        files = spec.get("files")
        if not isinstance(files, list) or not files or len(files) > MAX_ZIP_FILES:
            raise ValueError(f"ZIP musi zawierać od 1 do {MAX_ZIP_FILES} plików")

        normalized = []
        seen = set()
        total = 0
        for item in files:
            if not isinstance(item, dict):
                raise ValueError("Każdy element files musi zawierać path i content")
            path = _safe_zip_path(item.get("path"))
            content = item.get("content")
            if not isinstance(content, str):
                raise ValueError("Zawartość pliku ZIP musi być tekstem")
            if path in seen:
                raise ValueError("Powtórzona ścieżka w ZIP: " + path)
            seen.add(path)
            raw = content.encode("utf-8")
            total += len(raw)
            if total > MAX_ZIP_BYTES:
                raise ValueError("Projekt ZIP przekracza limit 8 MB")
            normalized.append((path, raw))

        target = (folder / filename).resolve()
        if target.parent != folder.resolve():
            raise ValueError("Nieprawidłowa ścieżka archiwum")
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path, raw in normalized:
                archive.writestr(path, raw)
    else:
        raise ValueError("kind musi mieć wartość 'file' albo 'zip'")

    try:
        os.chmod(target, 0o600)
    except OSError:
        pass

    return {
        "filename": filename,
        "download_url": f"/api/files/download/{filename}",
    }


@file_generator.post("/api/files/create")
def create_generated_file():
    user_id, error = _current_user()
    if error:
        return error

    data = request.get_json(silent=True) or {}
    try:
        result = save_generated_file(user_id, data)
        return jsonify(success=True, **result), 201
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    except OSError:
        return jsonify(error="Nie udało się zapisać pliku na serwerze"), 500


@file_generator.get("/api/files/download/<path:filename>")
def download_generated_file(filename):
    user_id, error = _current_user()
    if error:
        return error

    try:
        filename = _safe_filename(filename)
        folder = _user_dir(user_id).resolve()
        target = (folder / filename).resolve()
        if target.parent != folder or not target.is_file():
            abort(404)
        return send_file(
            target,
            as_attachment=True,
            download_name=filename,
            mimetype="application/zip" if target.suffix.lower() == ".zip"
            else "application/octet-stream",
            max_age=0,
        )
    except ValueError:
        abort(404)
