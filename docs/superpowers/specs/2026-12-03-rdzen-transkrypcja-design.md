# Wsparcie rozmowy — część 1: rdzeń (przechwyt audio + transkrypcja na żywo)

Data: 2026-12-03
Status: projekt zaakceptowany w rozmowie, do przeglądu przez użytkownika

## 1. Kontekst i cel całego projektu

Aplikacja na Windows, która podczas telekonferencji (MS Teams, Google Meet, ewentualnie Zoom — aplikacje desktopowe lub w przeglądarce) przechwytuje rozmowę, transkrybuje ją na żywo, podpowiada odpowiedzi i pytania, a po rozmowie tworzy podsumowanie.

Projekt jest podzielony na trzy części, każda z osobną specyfikacją, planem i implementacją:

1. **Rdzeń (ten dokument)** — przechwyt dźwięku z mikrofonu i z wyjścia audio, transkrypcja na żywo z podziałem na mówców, okienko na wierzchu, zapis transkryptu.
2. **Podpowiedzi** — wykrywanie pytań, podpowiedzi odpowiedzi i pytań (Claude), kontekst wczytywany przed rozmową.
3. **Podsumowanie** — podsumowanie rozmowy z pełnego transkryptu (Claude).

Rdzeń musi być zaprojektowany tak, by części 2 i 3 były osobnymi modułami subskrybującymi transkrypt — bez zmian w rdzeniu.

## 2. Ustalone wymagania

| Obszar | Decyzja |
|---|---|
| Platforma | Aplikacja desktopowa Windows (Windows 10/11) |
| Komunikatory | Dowolne — przechwyt na poziomie dźwięku systemu, bez integracji z Teams/Meet/Zoom |
| Uczestnicy | Użytkownik + zwykle 2–4 osoby po drugiej stronie → potrzebne rozróżnianie mówców na kanale rozmówców |
| Język | PL albo EN, wybierany ręcznie przed startem sesji; bez przełączania w trakcie |
| Słuchawki | Użytkownik zawsze używa słuchawek → brak usuwania echa |
| Przetwarzanie danych | Wyłącznie w UE (RODO) |
| Transkrypcja | Soniox, region UE (transkrypcja strumieniowa, PL/EN, diaryzacja na żywo) |
| Model językowy (części 2–3) | Claude przez AWS Bedrock, profil `eu.anthropic.claude-opus-5-5` wywoływany z `eu-central-1` (API Anthropic nie ma regionu UE) |
| Sprzęt użytkownika | i5-1145G7, Intel Iris Xe, 16 GB RAM — brak GPU NVIDIA, więc transkrypcja lokalna odpada |
| Język programowania | Python 3.12, interfejs PySide6 |

## 3. Architektura

Jeden proces Pythona. Pętla zdarzeń Qt zintegrowana z asyncio przez `qasync`. Wywołania zwrotne przechwytu audio działają w wątkach PortAudio i przekazują dane do asyncio przez `loop.call_soon_threadsafe`.

```
src/wsparcie_rozmowa/
├─ audio/capture.py      przechwyt: mikrofon + loopback WASAPI
├─ stt/base.py           interfejs Transcriber + typy zdarzeń
├─ stt/soniox.py         implementacja Soniox
├─ stt/fake.py           atrapa do testów i pracy bez klucza
├─ transcript/model.py   transkrypt — wspólne dane, publikuje zmiany
├─ storage/writer.py     przyrostowy zapis na dysk
├─ ui/overlay.py         okienko zawsze na wierzchu
├─ ui/settings.py        okno ustawień (klucz API, folder zapisu)
├─ config.py             ustawienia + klucze (keyring)
└─ app.py                orkiestracja sesji
tests/
pyproject.toml           zależności zarządzane przez uv
```

### 3.1 `audio/capture`

- Dwa źródła: **MicrophoneSource** (domyślne urządzenie wejściowe = „Ja”) oraz **LoopbackSource** (loopback WASAPI domyślnego urządzenia wyjściowego = „Rozmówcy”).
- Biblioteka: `PyAudioWPatch` (PortAudio z obsługą loopback WASAPI).
- Normalizacja do wspólnego formatu: PCM 16-bit, 16 kHz, mono (downmix + resampling, np. `soxr`/`numpy`).
- Wyjście: kawałki ~100 ms wraz ze znacznikiem czasu przechwytu (zegar monotoniczny względem startu sesji).
- Udostępnia bieżący poziom sygnału (RMS) dla wskaźników w UI.
- Wykrywa błąd urządzenia (odłączenie, zmiana domyślnego) i otwiera ponownie bieżące urządzenie domyślne.

### 3.2 `stt` — interfejs transkrypcji

```python
class Transcriber(Protocol):
    async def start(self, language: Literal["pl", "en"], diarization: bool) -> None: ...
    async def send_audio(self, chunk: AudioChunk) -> None: ...
    async def stop(self) -> None: ...          # czeka na finalizację ostatnich fragmentów
    def events(self) -> AsyncIterator[SttEvent]: ...

@dataclass
class SttEvent:
    kind: Literal["partial", "final", "status", "error"]
    text: str
    speaker: str | None      # id mówcy od dostawcy (tylko przy diaryzacji)
    t_start: float           # sekundy od startu sesji
    t_end: float
```

- Każde źródło audio ma osobną instancję `Transcriber` (osobne połączenie z dostawcą).
- Kanał mikrofonu: `diarization=False`, wszystkie wypowiedzi to „Ja”.
- Kanał loopback: `diarization=True`; id mówców dostawcy mapowane na „Rozmówca 1”, „Rozmówca 2”… w kolejności pierwszego pojawienia się.
- Reszta aplikacji zna tylko ten interfejs — zmiana dostawcy = nowa implementacja w `stt/`.

### 3.3 `stt/soniox`

- Połączenie strumieniowe (WebSocket / oficjalne SDK Python) z endpointem regionu UE.
- Konfiguracja: wskazówka języka (`pl` lub `en`), diaryzacja wg parametru, wykrywanie końca wypowiedzi.
- Przeliczanie czasów tokenów dostawcy na czas sesji (offset startu połączenia).
- Ponowne łączenie z wykładniczym odstępem; bufor pierścieniowy 30 s audio w pamięci wysyłany po odzyskaniu połączenia.

### 3.4 `transcript/model`

- **Wypowiedź (Utterance):** kanał (`mic`/`loopback`), etykieta mówcy, tekst, `t_start`, `t_end`, `is_final`.
- Wypowiedź tworzą kolejne tokeny tego samego mówcy z tego samego kanału; nowa wypowiedź zaczyna się przy zmianie mówcy, przerwie ≥ 1,5 s lub sygnale końca wypowiedzi od dostawcy.
- Tekst wstępny (`partial`) danej wypowiedzi jest zastępowany kolejnymi wersjami, aż do wersji ostatecznej.
- Wypowiedzi z obu kanałów są sortowane po `t_start`.
- Znacznik przerwy: `Gap(t_start, t_end, channel)` gdy audio zostało utracone.
- Publikuje zdarzenia `utterance_updated` i `utterance_finalized` — subskrybują je UI, zapis oraz (w przyszłości) moduły części 2 i 3.

### 3.5 `storage/writer`

Folder sesji: `Dokumenty\Wsparcie_rozmowa\RRRR-MM-DD_GGMM\` (folder bazowy konfigurowalny).

- `transkrypt.md` — do czytania; nagłówek (data, język, czas trwania uzupełniany przy Stop), linie `**[12:31] Rozmówca 1:** tekst`.
- `transkrypt.jsonl` — jedna linia JSON na każdą ostateczną wypowiedź lub przerwę: `{"type": "utterance", "t_start", "t_end", "channel", "speaker", "text"}`; wejście dla części 3.
- `meta.json` — start sesji, język, dostawca transkrypcji, wersja aplikacji, czas trwania.
- Dopisywanie po każdej ostatecznej wypowiedzi z `flush` — awaria nie traci zapisanych wypowiedzi.

### 3.6 `config`

- Ustawienia w `%APPDATA%\Wsparcie_rozmowa\config.json`: domyślny język, folder zapisu, położenie i rozmiar okna, flaga „nie przypominaj o słuchawkach”.
- Klucze API wyłącznie w Menedżerze poświadczeń Windows przez `keyring` — nigdy w plikach.

### 3.7 `ui/overlay`

Małe okno PySide6 zawsze na wierzchu, z możliwością zmiany rozmiaru, zapamiętuje położenie i rozmiar.

- **Pasek sterowania:** Start/Stop, przełącznik PL/EN (zablokowany w trakcie sesji), wskaźniki poziomu mikrofonu i słuchawek, czas sesji, status połączenia.
- **Transkrypt:** każdy mówca ma swój kolor, wypowiedzi „Ja” wyróżnione tłem, tekst wstępny szary kursywą. Automatyczne przewijanie; wstrzymane, gdy użytkownik przewinie w górę, wznowione po powrocie na dół.
- **Stopka:** ścieżka folderu zapisu; po Stop — link otwierający folder.

## 4. Przebieg sesji

1. Użytkownik wybiera język i klika Start.
2. Sprawdzenie: klucz Soniox w keyring, dostępność mikrofonu i wyjścia audio. Przy pierwszym uruchomieniu przypomnienie o słuchawkach (z opcją wyłączenia).
3. Utworzenie folderu sesji, otwarcie dwóch połączeń Soniox, start przechwytu.
4. W trakcie: audio → `Transcriber` → `SttEvent` → `Transcript` → UI i zapis.
5. Stop: zatrzymanie przechwytu → finalizacja obu połączeń (czekanie na ostatnie fragmenty, limit 10 s) → domknięcie plików i `meta.json` → link do folderu.

## 5. Obsługa błędów

| Sytuacja | Zachowanie |
|---|---|
| Zerwane połączenie z Soniox | Status „Łączenie ponownie…”, ponawianie z odstępem wykładniczym; do 30 s audio buforowane i dosyłane; dłuższa przerwa → znacznik `[przerwa w transkrypcji GG:MM–GG:MM]` w transkrypcie |
| Odłączone/zmienione urządzenie audio | Ponowne otwarcie bieżącego urządzenia domyślnego, komunikat w pasku stanu |
| Brak/nieprawidłowy klucz API | Czytelny komunikat + okno ustawień |
| Awaria aplikacji | Transkrypt zachowany do ostatniej ostatecznej wypowiedzi |
| Diagnostyka | Log w `%LOCALAPPDATA%\Wsparcie_rozmowa\logs` — tylko zdarzenia techniczne, **bez treści rozmów** |

## 6. Testy

- **Automatyczne (pytest), bez sieci i kosztów:**
  - `transcript`: składanie wypowiedzi z tokenów, zastępowanie tekstu wstępnego, kolejność między kanałami, znaczniki przerw;
  - `storage`: format plików, zapis przyrostowy;
  - `audio`: downmix i resampling na syntetycznych sygnałach (sinus, cisza);
  - `stt/soniox`: parsowanie odpowiedzi na nagranych przykładowych wiadomościach serwera, przeliczanie czasów, logika ponownego łączenia z atrapą serwera.
- **Atrapa `stt/fake`:** odtwarza scenariusz rozmowy — pozwala uruchomić całą aplikację bez klucza i kosztów.
- **Ręczny test z prawdziwym Soniox:** testowe nagranie PL (plik WAV) przepuszczone przez API — ocena jakości i opóźnień.
- **Test akceptacyjny:** prawdziwa rozmowa w Teams z 2–3 osobami.

## 7. Kryteria ukończenia części 1

1. Oba kanały transkrybowane na żywo; cele do zmierzenia: tekst wstępny ≤ ~1 s, ostateczny ≤ ~3 s od wypowiedzi.
2. 2–4 rozmówców rozróżnianych w stopniu użytecznym w praktyce (ocena użytkownika w teście akceptacyjnym).
3. Działa z Teams (aplikacja desktopowa) oraz Teams/Meet w przeglądarce.
4. Po Stop i po awarii transkrypt na dysku jest kompletny do ostatniej ostatecznej wypowiedzi.
5. Testy automatyczne przechodzą.

## 8. Poza zakresem części 1

Podpowiedzi i integracja z Claude (część 2), podsumowanie (część 3), zmiana nazw mówców na imiona, globalne skróty klawiszowe, przezroczystość okna, automatyczne wykrywanie spotkania, usuwanie echa, przełączanie języka w trakcie, pakowanie do `.exe`.

## 9. Uruchamianie i przygotowanie

- Uruchamianie z kodu źródłowego: `uv run wsparcie-rozmowa`, skrót `.bat` na pulpicie.
- Użytkownik zakłada konto Soniox, wybiera region UE i generuje klucz API; klucz wpisuje w oknie ustawień aplikacji.
- Konto AWS (Bedrock) potrzebne dopiero w części 2.

## 10. Do zweryfikowania na początku implementacji

- Dokładny endpoint UE Soniox i sposób wyboru regionu (dokumentacja data residency).
- Czy Soniox przyjmuje dosyłanie zbuforowanego audio szybciej niż w czasie rzeczywistym; jeśli nie — dosyłanie w tempie rzeczywistym.
- Ewentualne limity długości jednej sesji strumieniowej Soniox (jeśli istnieją — przezroczysta rotacja połączenia).
- Jakość diaryzacji na kanale loopback (mieszany dźwięk kilku osób z kompresją komunikatora).
- Umowa powierzenia przetwarzania danych (DPA) Soniox.
