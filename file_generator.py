from __future__ import annotations

import io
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


@file_generator.post("/api/files/create")
def create_generated_file():
    user_id, error = _current_user()
    if error:
        return error

    data = request.get_json(silent=True) or {}
    kind = data.get("kind", "file")

    try:
        filename = _safe_filename(data.get("filename"))
        folder = _user_dir(user_id)

        if kind == "file":
            content = data.get("content")
            if not isinstance(content, str):
                return jsonify(error="Pole content musi być tekstem"), 400
            raw = content.encode("utf-8")
            if len(raw) > MAX_FILE_BYTES:
                return jsonify(error="Plik przekracza limit 2 MB"), 413
            if Path(filename).suffix.lower() == ".zip":
                return jsonify(error="Dla ZIP użyj kind='zip' i pola files"), 400

            target = (folder / filename).resolve()
            if target.parent != folder.resolve():
                return jsonify(error="Nieprawidłowa ścieżka pliku"), 400
            target.write_bytes(raw)

        elif kind == "zip":
            if Path(filename).suffix.lower() != ".zip":
                return jsonify(error="Archiwum musi mieć rozszerzenie .zip"), 400
            files = data.get("files")
            if not isinstance(files, list) or not files or len(files) > MAX_ZIP_FILES:
                return jsonify(error=f"ZIP musi zawierać od 1 do {MAX_ZIP_FILES} plików"), 400

            normalized = []
            seen = set()
            total = 0
            for item in files:
                if not isinstance(item, dict):
                    return jsonify(error="Każdy element files musi zawierać path i content"), 400
                path = _safe_zip_path(item.get("path"))
                content = item.get("content")
                if not isinstance(content, str):
                    return jsonify(error="Zawartość pliku ZIP musi być tekstem"), 400
                if path in seen:
                    return jsonify(error="Powtórzona ścieżka w ZIP: " + path), 400
                seen.add(path)
                raw = content.encode("utf-8")
                total += len(raw)
                if total > MAX_ZIP_BYTES:
                    return jsonify(error="Projekt ZIP przekracza limit 8 MB"), 413
                normalized.append((path, raw))

            target = (folder / filename).resolve()
            if target.parent != folder.resolve():
                return jsonify(error="Nieprawidłowa ścieżka archiwum"), 400
            with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for path, raw in normalized:
                    archive.writestr(path, raw)
        else:
            return jsonify(error="kind musi mieć wartość 'file' albo 'zip'"), 400

        try:
            os.chmod(target, 0o600)
        except OSError:
            pass

        return jsonify(
            success=True,
            filename=filename,
            download_url=f"/api/files/download/{filename}",
        ), 201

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
