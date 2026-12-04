# Wsparcie rozmowy — część 1: rdzeń (przechwyt audio + transkrypcja na żywo)

Data: 2026-12-03
Status: zaakceptowany; uzupełniony przy planowaniu implementacji (sekcje 3, 5, 9, 10)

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
| Model językowy (części 2–3) | Claude przez AWS Bedrock, profil `eu.anthropic.claude-opus-5-5` wywoływany z `eu-central-1` (API Anthropic nie ma regionu UE); profil UE jest o 10% droższy od globalnego — zaakceptowane |
| Sprzęt użytkownika | i5-1145G7, Intel Iris Xe, 16 GB RAM — brak GPU NVIDIA, więc transkrypcja lokalna odpada |
| Język programowania | Python 3.12, interfejs PySide6 |

## 3. Architektura

Jeden proces Pythona. Pętla zdarzeń Qt zintegrowana z asyncio przez `qasync`. Wywołania zwrotne przechwytu audio działają w wątkach PortAudio i przekazują dane do asyncio przez `loop.call_soon_threadsafe`.

```
src/wsparcie_rozmowa/
├─ audio/types.py           AudioChunk, CaptureError, stałe formatu
├─ audio/convert.py         downmix + resampling do 16 kHz mono, poziom RMS
├─ audio/pacer.py           oś czasu kanału + dosypywanie ciszy
├─ audio/capture.py         przechwyt: mikrofon + loopback WASAPI
├─ audio/null.py            atrapa przechwytu (tryb demo)
├─ stt/base.py              interfejs Transcriber + typy zdarzeń
├─ stt/soniox_protocol.py   format wiadomości Soniox (czyste funkcje)
├─ stt/soniox.py            połączenie z Soniox, bufor, ponowne łączenie
├─ stt/fake.py              atrapa transkrypcji (tryb demo)
├─ transcript/model.py      transkrypt — wspólne dane, publikuje zmiany
├─ storage/writer.py        przyrostowy zapis na dysk
├─ session.py               sesja rozmowy: spina audio, transkrypcję, transkrypt i zapis
├─ config.py                ustawienia + klucze (keyring)
├─ ui/render.py             transkrypt → HTML (czyste funkcje)
├─ ui/dialogs.py            okna modalne zgodne z qasync
├─ ui/settings.py           okno ustawień
├─ ui/overlay.py            okienko zawsze na wierzchu
└─ app.py                   punkt startowy, tryb --demo
tests/
scripts/                    ręczne testy: audio, Soniox
pyproject.toml              zależności zarządzane przez uv
```

### 3.1 `audio`

- Dwa źródła w `CaptureManager`: mikrofon (domyślne urządzenie wejściowe WASAPI = „Ja”) oraz loopback domyślnego urządzenia wyjściowego WASAPI (= „Rozmówcy”). Biblioteka: `PyAudioWPatch`.
- Strumienie otwierane w natywnym formacie urządzenia; `Downmixer` zamienia je na PCM 16-bit, 16 kHz, mono (uśrednienie kanałów + strumieniowy resampling `soxr`). Fragmenty ~100 ms.
- **`Pacer`** nadaje każdemu fragmentowi znacznik czasu na osi czasu sesji. Loopback WASAPI nie dostarcza danych w ciszy, więc gdy kanał milczy od ≥ 0,4 s, a jego oś opóźnia się względem zegara o > 0,3 s, `Pacer` dosypuje ciszę. Spóźnione, ale płynące dane (np. mikrofon z opóźnieniem sterownika) nie są dopełniane, żeby cisza nie trafiła w środek mowy. Dzięki temu czasy z Soniox odpowiadają czasowi sesji w obu kanałach, a połączenie nie wygasa w ciszy.
- Poziom sygnału (RMS) dla wskaźników w UI.
- **Kontrola sprawności co ~1 s:** jeśli strumień przestał działać lub mikrofon nie dostarcza danych od 2 s (np. odłączone słuchawki), przechwyt jest restartowany na bieżących urządzeniach domyślnych. Przycisk „↻” w okienku wymusza restart ręcznie (np. gdy zmieniono domyślne urządzenie, a stare nadal jest podłączone — PortAudio nie wykrywa tego automatycznie).

### 3.2 `stt` — interfejs transkrypcji

```python
@dataclass(frozen=True)
class Token:            # fragment tekstu z czasem na osi sesji
    text: str
    t_start: float
    t_end: float
    speaker: str | None = None

@dataclass(frozen=True)
class SttUpdate:        # jedna odpowiedź dostawcy
    final: tuple[Token, ...] = ()    # nowe tokeny ostateczne (dopisywane)
    partial: tuple[Token, ...] = ()  # bieżący ogon wstępny (zastępowany)
    endpoint: bool = False           # koniec wypowiedzi

SttStatus(state: connecting|connected|reconnecting|stopped|error, message)
SttGap(t_start, t_end)               # utracone audio

class Transcriber(Protocol):
    async def start(self) -> None: ...
    def send_audio(self, chunk: AudioChunk) -> None: ...
    async def stop(self, timeout: float = 10.0) -> None: ...
```

- Zdarzenia przekazywane wywołaniem zwrotnym `on_event` podanym przy tworzeniu.
- Każde źródło audio ma osobną instancję `Transcriber`. Kanał mikrofonu: bez diaryzacji, wszystko to „Ja”. Kanał loopback: z diaryzacją; id mówców mapowane na „Rozmówca 1”, „Rozmówca 2”… w kolejności pierwszego pojawienia się.
- Reszta aplikacji zna tylko ten interfejs — zmiana dostawcy = nowa implementacja w `stt/`.

### 3.3 `stt/soniox`

- WebSocket `wss://stt-rt.eu.soniox.com/transcribe-websocket`, autoryzacja nagłówkiem `Authorization: Bearer <klucz>`, model `stt-rt-v6`, `pcm_s16le` 16 kHz mono, `language_hints` = wybrany język (ścisłe), diaryzacja wg kanału. Wykrywanie końca wypowiedzi (`<end>`) konfigurowane per kanał: domyślnie włączone dla mikrofonu, wyłączone dla kanału rozmówców (wg dokumentacji Soniox pogarsza diaryzację) — do potwierdzenia testem A/B (sekcja 10).
- Koniec strumienia: pusta ramka tekstowa; odczyt do odpowiedzi `finished`.
- Bufor 30 s audio (wysłane-niesfinalizowane + niewysłane). Fragmenty potwierdzone przez `final_audio_proc_ms` są zwalniane; fragment przecinający tę granicę jest przycinany, żeby po ponownym połączeniu nie dublować słów. Po zerwaniu połączenia niesfinalizowane audio jest wysyłane ponownie na nowym połączeniu, a czasy przeliczane od początku tego audio.
- Ponowne łączenie z odstępem 1, 2, 4, 8, 10 s. Błędy 400/401/402/403 są krytyczne (bez ponawiania), pozostałe — ponawiane.
- Przepełnienie bufora → jedno zbiorcze `SttGap` po odzyskaniu połączenia.
- Niezrozumiała odpowiedź serwera jest pomijana (wpis w logu); nieprzewidziany wyjątek kończy transkrypcję kanału zdarzeniem `SttStatus("error")`, a nie cichą awarią.

### 3.4 `transcript/model`

- **Wypowiedź (Utterance):** kanał (`mic`/`loopback`), etykieta mówcy, tekst ostateczny, tekst wstępny, `t_start`, `t_end`, `is_final`.
- Wypowiedź tworzą kolejne tokeny ostateczne tego samego mówcy z tego samego kanału; nowa wypowiedź zaczyna się przy zmianie mówcy, przerwie ≥ 1,5 s lub `endpoint`. Wypowiedź bez tekstu wstępnego, do której od 3 s nie przybyły tokeny, jest zamykana (potrzebne na kanale bez `<end>`).
- Tekst wstępny jest zastępowany przy każdej aktualizacji; wypowiedzi otwarte (niesfinalizowane) są dostępne osobno dla UI.
- Wypowiedzi z obu kanałów są sortowane po `t_start`.
- Numery rozmówców nadaje transkrypt przy pierwszej ostatecznej wypowiedzi danego mówcy (tekst wstępny ich nie nadaje). Ograniczenie: identyfikatory mówców Soniox obowiązują w obrębie jednego połączenia — po ponownym połączeniu „Rozmówca 1” może oznaczać inną osobę (do obserwacji w teście akceptacyjnym).
- Znacznik przerwy: `Gap(channel, t_start, t_end)`.
- Publikuje zdarzenia: wpis sfinalizowany (dla zapisu i przyszłych modułów części 2 i 3) oraz zmiana (dla UI).

### 3.5 `storage/writer`

Folder sesji: `<katalog aplikacji>\Rozmowy\RRRR-MM-DD_GGMM\` (folder bazowy zmieniany w Ustawieniach; przy kolizji nazwy dopisywany sufiks `_2`, `_3`…). Domyślnie nie w Dokumentach — te bywają synchronizowane z OneDrive, co kłóci się z wymogiem przetwarzania w UE. Zapisywany jest tylko tekst (~0,5 MB/h), przyrostowo w trakcie rozmowy; przy Start aplikacja ostrzega, gdy na dysku jest < 100 MB wolnego miejsca.

- `transkrypt.md` — do czytania; nagłówek (data, język, czas trwania przy Stop), linie `**[mm:ss] Rozmówca 1:** tekst`. Dopisywany na bieżąco; przy Stop przepisywany w kolejności czasowej.
- `transkrypt.jsonl` — jedna linia JSON na wpis: `{"type": "utterance", "t_start", "t_end", "channel", "speaker", "text"}` lub `{"type": "gap", ...}`; wejście dla części 3.
- `meta.json` — start sesji, język, dostawca transkrypcji, wersja aplikacji, czas trwania.
- Zapis z `flush` po każdym wpisie — awaria aplikacji nie traci zapisanych wypowiedzi.

### 3.6 `config`

- Ustawienia w `%APPDATA%\Wsparcie_rozmowa\config.json`: domyślny język, folder zapisu, położenie i rozmiar okna, flaga przypomnienia o słuchawkach.
- Klucze API wyłącznie w Menedżerze poświadczeń Windows przez `keyring` — nigdy w plikach.

### 3.7 `ui`

Małe okno PySide6 zawsze na wierzchu, z możliwością zmiany rozmiaru, zapamiętuje położenie i rozmiar. Jasny schemat kolorów wymuszony (czytelność niezależnie od motywu Windows).

- **Pasek sterowania:** Start/Stop, wybór PL/EN (zablokowany w trakcie sesji), wskaźniki poziomu mikrofonu i słuchawek, czas sesji, „↻” (restart urządzeń audio), „⚙” (ustawienia).
- **Status:** stan połączenia z transkrypcją i ewentualne problemy z audio.
- **Transkrypt:** każdy mówca ma swój kolor, wypowiedzi „Ja” wyróżnione tłem, tekst wstępny szary kursywą. Odświeżanie co 200 ms; wyświetlane ostatnie 300 wpisów (starsze w pliku). Automatyczne przewijanie wstrzymane, gdy użytkownik przewinie w górę.
- **Stopka:** ścieżka zapisu; po Stop — link otwierający folder.
- Okna modalne otwierane bez zagnieżdżonej pętli zdarzeń (`dialog.open()` + oczekiwanie na wynik), żeby nie kolidowały z qasync.

## 4. Przebieg sesji

1. Użytkownik wybiera język i klika Start.
2. Sprawdzenie klucza Soniox; przy włączonej opcji — przypomnienie o słuchawkach (z „Nie pokazuj ponownie”).
3. Utworzenie folderu sesji i plików, uruchomienie dwóch połączeń Soniox, start przechwytu. Błąd na tym etapie → komunikat i sprzątanie (połączenia zamknięte, pliki domknięte).
4. W trakcie: audio → `Pacer` → `Transcriber` → zdarzenia → `Transcript` → UI i zapis.
5. Stop: zatrzymanie przechwytu → finalizacja obu połączeń (limit 10 s) → domknięcie plików i `meta.json` → link do folderu.

## 5. Obsługa błędów

| Sytuacja | Zachowanie |
|---|---|
| Zerwane połączenie z Soniox | Status „Łączenie z usługą transkrypcji…”, ponawianie z odstępem; niesfinalizowane audio wysyłane ponownie; przepełnienie bufora 30 s → znacznik `[przerwa w transkrypcji (kanał) mm:ss–mm:ss]` |
| Błąd krytyczny Soniox (zły klucz, brak środków, brak dostępu) | Sesja zatrzymana, komunikat z treścią błędu i wskazówką sprawdzenia klucza / dostępu do regionu UE |
| Odłączone urządzenie audio | Automatyczny restart przechwytu na bieżących urządzeniach domyślnych; komunikat w statusie, jeśli się nie uda (ponawiane co ~1 s) |
| Zmienione urządzenie domyślne (stare nadal podłączone) | Przycisk „↻” |
| Brak klucza API | Komunikat + okno ustawień |
| Awaria aplikacji | Transkrypt zachowany do ostatniej ostatecznej wypowiedzi |
| Diagnostyka | Log w `%LOCALAPPDATA%\Wsparcie_rozmowa\Logs\app.log` (rotacja 3 × 1 MB) — tylko zdarzenia techniczne, **bez treści rozmów** |

## 6. Testy

- **Automatyczne (pytest), bez sieci zewnętrznej i kosztów:** konwersja audio, `Pacer`, protokół Soniox, `SonioxTranscriber` z lokalnym serwerem udającym Soniox (strumień, zły klucz, ponowne łączenie, przepełnienie bufora), atrapa transkrypcji, transkrypt, zapis, ustawienia i klucze (keyring w pamięci), sesja z atrapami, renderowanie HTML, utworzenie okna (offscreen).
- **Tryb `--demo`:** cała aplikacja z atrapami przechwytu i transkrypcji — bez klucza i kosztów.
- **Ręczne:** `scripts/sprawdz_audio.py` (nagranie obu kanałów do WAV), `scripts/test_soniox_plik.py` (plik WAV przez Soniox UE: jakość, opóźnienia, diaryzacja).
- **Test akceptacyjny:** prawdziwa rozmowa w Teams z 2–3 osobami.

## 7. Kryteria ukończenia części 1

1. Oba kanały transkrybowane na żywo; cele do zmierzenia: tekst wstępny ≤ ~1 s, ostateczny ≤ ~3 s od wypowiedzi.
2. 2–4 rozmówców rozróżnianych w stopniu użytecznym w praktyce (ocena użytkownika w teście akceptacyjnym).
3. Działa z Teams (aplikacja desktopowa) oraz Teams/Meet w przeglądarce.
4. Po Stop i po awarii transkrypt na dysku jest kompletny do ostatniej ostatecznej wypowiedzi.
5. Testy automatyczne przechodzą.

## 8. Poza zakresem części 1

Podpowiedzi i integracja z Claude (część 2), podsumowanie (część 3), zmiana nazw mówców na imiona, globalne skróty klawiszowe, przezroczystość okna, automatyczne wykrywanie spotkania, automatyczne wykrywanie zmiany urządzenia domyślnego (bez odłączenia), usuwanie echa, przełączanie języka w trakcie, pakowanie do `.exe`.

## 9. Uruchamianie i przygotowanie

- Uruchamianie z kodu źródłowego: `uv run wsparcie-rozmowa` (tryb demo: `--demo`), skrót `uruchom.bat`.
- Użytkownik w konsoli Soniox: zamawia dostęp do regionu UE (Security & compliance → Region access; wymaga akceptacji Soniox), tworzy projekt w regionie UE, generuje klucz API i wpisuje go w ustawieniach aplikacji.
- Konto AWS (Bedrock) potrzebne dopiero w części 2.

## 10. Do zweryfikowania na początku implementacji

- ~~Endpoint UE Soniox~~ — ustalony: `stt-rt.eu.soniox.com`, region wybierany na poziomie projektu (klucz projektu UE).
- Czy Soniox przyjmuje dosyłanie zbuforowanego audio szybciej niż w czasie rzeczywistym (test `--szybko` w `scripts/test_soniox_plik.py`).
- ~~Limit długości sesji~~ — ustalony: 300 minut audio na strumień; przekroczenie (413) obsługiwane jak zerwanie połączenia.
- Jakość diaryzacji na kanale loopback (mieszany dźwięk kilku osób z kompresją komunikatora).
- Test A/B wykrywania końca wypowiedzi na kanale rozmówców (`--diaryzacja --endpoint off` vs `on`): rozróżnianie mówców i opóźnienie zamykania wypowiedzi.
- Umowa powierzenia przetwarzania danych (DPA) Soniox.
