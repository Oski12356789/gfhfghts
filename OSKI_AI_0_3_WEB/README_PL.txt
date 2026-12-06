OSKI AI 0.3 WEB — InstaBox + Ollama + Qwen3:1.7B
=================================================

To jest internetowa wersja przesłanego OSKI AI 0.3. Zachowuje:
- polski system prompt i format plików <file path="Projekt/plik">...</file>
- streaming odpowiedzi z Ollama, temperaturę 0.2, num_ctx 4096 i num_predict 4096
- automatyczne tytuły rozmów (2–5 słów)
- automatyczny zapis i otwieranie historii rozmów
- tworzenie folderów projektów na serwerze i pobieranie projektu jako ZIP
- licznik czasu oraz szacunkowy pasek i wykres postępu
- ciemny interfejs z niebieskim akcentem, dostosowany do telefonu
Model ustawiony domyślnie: qwen3:1.7b.

WAŻNE: strona musi działać przez HTTPS, jeśli jest dostępna z Internetu.
Hasło OSKI_PASSWORD zabezpiecza API. Nie udostępniaj publicznie portu bez hasła.

INSTALACJA NA INSTABox (w terminalu VM)
1. Prześlij i rozpakuj ZIP na VM, np. do katalogu ~/OSKI_AI_WEB.
2. Upewnij się, że Ollama działa:
   ollama list
   ollama ps
   Jeśli modelu nie ma:
   ollama pull qwen3:1.7b
3. Wejdź do katalogu:
   cd ~/OSKI_AI_WEB
4. Ustaw własne hasło (wymyśl długie, nie używaj hasła z innych kont):
   export OSKI_PASSWORD='TU_WPISZ_WLASNE_HASLO'
5. Uruchom:
   bash start.sh
6. W panelu InstaBox ustaw publiczny port aplikacji na 8000 / HTTP wewnątrz VM.
   Jeśli platforma daje domenę HTTPS/proxy, użyj jej. Nie wystawiaj portu Ollama 11434 do Internetu.
7. Otwórz adres strony. Przy pierwszym wejściu wpisz hasło.

PRZYCISKI URUCHOM/ZATRZYMAJ AI
- URUCHOM AI ładuje Qwen3:1.7B do pamięci na 30 minut.
- ZATRZYMAJ wyładowuje model z RAM/VRAM.
- Nie zatrzymują całej usługi Ollama ani VM.

DANE
Rozmowy: data/chats/
Projekty: data/OSKI_AI_PROJECTS/
Dane są przechowywane na dysku VM. Zrób kopię zapasową folderu data/.
Przy automatycznym usypianiu VM strona i AI będą niedostępne do ponownego uruchomienia VM.

UWAGA O RÓŻNICY WZGLĘDEM APLIKACJI DESKTOPOWEJ
Wersja webowa odtwarza podstawowe funkcje programu. Zmiana folderu projektów
zastąpiona jest stałym katalogiem na serwerze, a przycisk otwierania folderu
zastąpiony listą projektów i pobieraniem ZIP. Nie uruchamia wygenerowanego kodu.
