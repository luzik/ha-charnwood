# Charnwood dla Home Assistanta

[![Checks](https://github.com/luzik/ha-charnwood/actions/workflows/checks.yml/badge.svg)](https://github.com/luzik/ha-charnwood/actions/workflows/checks.yml)
[![Version](https://img.shields.io/badge/version-0.8.4-blue)](custom_components/charnwood/manifest.json)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.12.2%2B-18bcf2)](hacs.json)
[![MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Integracja lokalna BLE udostępnia 25 odczytów i 6 elementów sterujących na karcie
jednego urządzenia. Utrzymuje połączenie z kominkiem, zajmuje jeden slot aktywnego
proxy i odświeża pomiary co 10 sekund. Działa bez MQTT, chmury i OpenWood.

Po połączeniu integracja odczytuje przez BLE numer seryjny, wersję oprogramowania
i model Aire z adresu aktualizacji firmware. Nie otwiera tego adresu. Brak danych
identyfikacyjnych nie blokuje pomiarów. Automatyczna nazwa wpisu zmienia się
na przykład na „Charnwood Aire 500”. Własne nazwy pozostają bez zmian.

<img src="docs/stove-light.png" width="47%" alt="Charnwood · Automatic"> <img src="docs/stove-dark.png" width="47%" alt="Charnwood · Thermostat">

*Podgląd karty z przykładowymi danymi w jasnym i ciemnym motywie.*

## Zgodność z kominkami

Producent wymienia te cztery modele w opisie aplikacji [Charnwood Control](https://play.google.com/store/apps/details?id=com.charnwood.charnwoodcontrol_v2). Możliwe, że integracja działa z całą tą grupą urządzeń I-Blu. Wspólna aplikacja nie gwarantuje jednak identycznego protokołu BLE.

| Model | Testy integracji | Firmware |
| --- | --- | --- |
| Aire 500 Intelligent | Potwierdzono z HA 2026.12.2 i ESPHome Bluetooth Proxy | `2.3.84 - 2.1.80` |
| Aire 300 Intelligent | Do sprawdzenia | — |
| Aire 700 Intelligent | Do sprawdzenia | — |
| Skye E700 | Do sprawdzenia | — |

Masz inny model lub firmware? [Daj znać, co działa](https://github.com/luzik/ha-charnwood/issues/new), także jeśli HA nie wykrywa kominka. Podaj model, wersję firmware, rodzaj połączenia (adapter lub proxy) oraz wynik wykrywania, parowania i odczytu temperatury. Pomiń numer seryjny i adres Bluetooth. Na niesprawdzonym modelu zacznij od samych odczytów.

## Instalacja przez HACS

Najpierw pobierz integrację w HACS. Po restarcie HA użyj drugiego przycisku.

[![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=luzik&repository=ha-charnwood&category=integration)
[![Add integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=charnwood)

W HACS wybierz **Niestandardowe repozytoria**, dodaj
`https://github.com/luzik/ha-charnwood` w kategorii **Integracja** i pobierz
Charnwood. Zrestartuj HA i przejdź do kroku 2 poniżej.

## Pierwsze uruchomienie

1. Umieść katalog `charnwood` w `custom_components` i zrestartuj Home Assistant.
2. W panelu **Ustawienia → Łączność → Bluetooth** sprawdź, czy kominek
   rozgłasza się w zasięgu adaptera obsługującego aktywne połączenia.
   ESPHome Bluetooth Proxy potrzebuje wolnego miejsca na połączenie GATT.
3. W **Ustawienia → Urządzenia i usługi** wybierz wykryty kominek lub
   **Dodaj integrację → Charnwood**. Wybierz właściwy adres Bluetooth.
4. Potwierdź dodanie kominka. HA automatycznie poprosi o szyfrowane połączenie
   i sprawdzi odczyt temperatury paleniska. Jeśli przycisk zamiga na niebiesko,
   naciśnij go. Połączenie może się udać również bez migania.
5. Otwórz kartę urządzenia. Pomiary i sterowanie pojawią się razem.
   Konfiguracja nie zmienia ustawień kominka.

Po aktualizacji zrestartuj HA. Zachowaj istniejący wpis i powiązanie BLE.

## Karta Charnwood

Po restarcie HA i dodaniu kominka odśwież stronę lub ponownie otwórz aplikację.
W edycji pulpitu wybierz **Dodaj kartę → Charnwood**. Jeden kominek zostanie
wybrany automatycznie. Jeśli masz kilka, wybierz urządzenie w edytorze i zapisz
kartę. Dla kolejnego kominka dodaj osobną kartę. Nie dodawaj ręcznie zasobu JS.

Dotknij odczytu, fazy spalania lub aktywnego trybu, aby zobaczyć szczegóły i dostępną historię.
Suwakiem wybierz poziom spalania (1–5) lub temperaturę i dotknij **Ustaw**.
Przesuwanie suwaka nie wysyła poleceń. Przyciski ± zmieniają ustawienie o jeden krok.
Rozwiń sekcję pod kartą, aby przełączyć wydłużone spalanie i sprawdzić
pozycje przepustnic. Tryb serwisowy pozostaje poza kartą.

Dla pięciu par faz spalania karta i HA pomijają końcówkę E przy fazach elektronicznych (kody 18–22). Ich odpowiedniki (1, 2, 4, 5, 8) wyróżnia litera P od „pasywny”. To umowne oznaczenie w integracji. Nie potwierdza wyłączenia sterownika.

## Sterowanie

- **Wybór trybu pracy** przełącza między automatyką a regulacją pokojową.
  Przed zmianą sprawdź zapamiętany poziom spalania i temperaturę zadaną.
- **Poziom spalania** 1–5 działa w trybie automatycznym.
- **Ustaw temperaturę pokojową** działa w trybie pokojowym od 16 do 30°C co 0,5°C.
- **Wydłużone spalanie** oraz **Powiadomienia o opale** mają osobne przełączniki.

Zwykła regulacja wymaga aktywnej fazy spalania, zamkniętych drzwiczek i prawidłowych
odczytów bez alarmów. W stanach specjalnych sterowanie
jest niedostępne. Jeśli pokrętło nie wskazuje poziomu 1–5, tryb zmień na
kominku lub w aplikacji. HA nie dobiera wówczas poziomu za użytkownika.

Przy szybkiej zmianie temperatury lub poziomu spalania integracja czeka 0,7 s
od ostatniego kliknięcia i wysyła końcową wartość. Po zmianie trybu porównuje
też wynik z kolejnym odczytem okresowym. Rozbieżność zapisuje w dzienniku HA
jako ostrzeżenie „Mode check”.

Używaj pod nadzorem. Nie zmieniaj równocześnie nastaw w aplikacji i HA.
Przy zmianie trybu HA zapisuje kolejno tryb (`0x0F`), poziom spalania
(`0x12`) i temperaturę zadaną (`0x03`). Obie nastawy pochodzą z odczytu
wykonanego tuż przed przełączeniem. Integracja nie przechowuje ich osobno.
Osobna regulacja zmienia tylko jeden rejestr.
Karta pokazuje żądaną zmianę podczas oczekiwania na odpowiedź.
Po zmianie temperatury zadanej lub poziomu spalania HA sprawdza wynik po sekundzie.
Jeśli odczyt nie potwierdzi zmiany, HA sprawdza go ponownie około 6 sekund po zapisie.
Po zmianie trybu HA czeka 6 sekund przed odczytem kontrolnym.
W tym czasie kolejne operacje dla tego kominka czekają w kolejce.
W razie przerwania część ustawień mogła już zostać zastosowana. HA sprawdza wynik po zapisie
i nie ponawia komendy. W razie błędu sprawdź stan na kominku.

Na Aire 500 Intelligent zweryfikowano odczyty i obie regulacje liczbowe.
### Test serwisowy (eksperymentalny)

[Instrukcja Charnwood, s. 6–7](https://www.charnwood.com/files/documents/instructions/aire300-500-700.pdf#page=6)
przewiduje test do sprawdzania dopływu powietrza podczas serwisu.
Używaj tylko przy całkowicie wygaszonym, zimnym kominku pod bezpośrednim
nadzorem. Nie uruchamiaj testu przez automatyzacje. Sam odczyt temperatury
nie wyklucza żaru. Sekwencję BLE sprawdzono tylko w symulacji.

- **Testowy (serwis)** jest dostępny w czuwaniu lub uśpieniu przy zamkniętych
  drzwiczkach, bez alarmów i z odczytem paleniska 1–40°C. Zakres jest dodatkową
  blokadą integracji. Zero bywa przejściowym odczytem po uruchomieniu.
- Po potwierdzeniu trybu integracja ustawia **50%**. **Dopływ powietrza (test)**
  reguluje jedną wspólną nastawę 0–100% co 1%. Pozycje trzech przepustnic
  pozostają odczytami. Przy braku potwierdzenia sprawdź stan na kominku.
- Po wyjściu przez HA wraca poziom sprzed testu. Po restarcie integracji
  lub przy pierwszym teście rozpoczętym poza HA integracja użyje poziomu 3.
  Według instrukcji otwarcie drzwi przywraca automat w sterowniku.


Źródłem informacji o protokole jest [dokumentacja OpenWood](https://github.com/trougnouf/openwood/blob/main/PROTOCOL.md).

## Dostępne odczyty

- Temperatury paleniska, pomieszczenia i elektroniki oraz nastawa temperatury.
- Intensywność spalania, otwarcie trzech przepustnic, faza i licznik czasu spalania.
- Tryb pracy, pozycja pokrętła, kod błędu i kod stanu specjalnego.
- Drzwiczki, spalanie, przegrzanie, wydłużone spalanie, potrzeba dołożenia opału,
  włączenie powiadomień o opale i usterka.

Brak dodatkowej charakterystyki powoduje niedostępność danego odczytu.
Integracja nie zastępuje alarmów ani zabezpieczeń kominka.

## Diagnostyka

- **Aktywny adapter Bluetooth** wskazuje adapter lub proxy, któremu HA przypisał
  połączenie. Przy braku jednoznacznego przypisania encja jest niedostępna.
- **Sygnał Bluetooth (RSSI)** pochodzi z ostatniego ogłoszenia odebranego przez
  ten adapter. Może być niedostępny w trakcie połączenia, nawet gdy pomiary działają.
- **Stan regulacji** opisuje dostępność regulacji w bieżącym trybie. Przełączniki
  i wybór trybu mają własne dodatkowe warunki.
- **Opis kodu sterownika** grupuje znane kody. Przy zgłoszeniu podaj również
  oryginalny kod liczbowy. Nieznany kod nie jest uznawany za brak usterki.

W menu wpisu integracji wybierz **Pobierz diagnostykę**. Integracja udostępnia
ostatnie odczyty, brakujące pola, model, wersje i typ ostatniego błędu bez nowego
połączenia BLE. Pomija numer seryjny, adresy i nazwy adapterów. Przed publicznym
udostępnieniem sprawdź cały plik, w tym informacje dodane przez HA.

## Połączenie Bluetooth

W trybie parowania integracja żąda szyfrowania przy każdym nawiązaniu
połączenia. Dotyczy to również wpisów z wersji 0.1.0. Po zerwaniu łącza
próba wznowienia nastąpi przy kolejnym odczycie. Jeśli HA wybierze inne
proxy, może dojść do nowego parowania.

Parowanie dotyczy konkretnego adaptera lub proxy. HA sam wybiera trasę
połączenia. Standardowe proxy ESPHome nie przekazuje do HA interaktywnego
potwierdzenia PIN. Nowe powiązanie może zastąpić najstarsze nieużywane
powiązanie kominka ([instrukcja producenta, str. 8](https://www.charnwood.com/files/documents/instructions/aire300-500-700.pdf#page=8)).
Usunięcie wpisu w HA nie usuwa kluczy parowania z urządzeń.

## Weryfikacja na Aire 500

- Porównaj temperaturę z odczytem paleniska w aplikacji Charnwood przy
  dwóch różnych temperaturach. Odczekaj co najmniej 10 sekund na aktualizację.
- Sprawdź, czy kolejne odczyty działają bez naciskania przycisku.
  Przy utracie połączenia sensor staje się niedostępny i wraca po udanym odczycie.
- Jeśli parowanie działa tylko raz, sprawdź w panelu Bluetooth, czy HA
  korzysta z tego samego proxy. W dzienniku debugowania
  `custom_components.charnwood` znajdziesz błędy BLE i surowy pomiar DATA 00.
- Jeśli HA nie wykrywa kominka, sprawdź rozgłaszaną nazwę i UUID usług.
  Automatyczne wykrywanie korzysta z dwóch UUID w `manifest.json`.
  Ręczne dodawanie uwzględnia też nazwy zaczynające się od `Charnwood`.

## Testy

Z katalogu repozytorium w środowisku Python Home Assistanta uruchom
`python3 -B -m unittest discover -s tests -v`.
Testy używają katalogu tymczasowego i symulują połączenie BLE.

## Ikona

[Ikona Charnwood](https://www.charnwood.com/wp-content/uploads/2026/07/cropped-favicon.webp) pochodzi ze strony producenta. Home Assistant od wersji 2026.3 wczytuje ją lokalnie z katalogu `brand`.
