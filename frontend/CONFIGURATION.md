# Konfiguracja w panelu Safety Home

Ten przewodnik prowadzi przez formularz **Safety Home → Konfiguracja** w Home
Assistant. Nie trzeba pisać YAML od zera. Panel zapisuje prywatny
`user_config.yml` aplikacji; polityka bezpieczeństwa i wartości systemowe są
dostarczane z aplikacją. Skrócony [szablon YAML](../backend/config/user_config.example.yml)
służy jako materiał techniczny. Pełny,
fikcyjny [przykład domu](../docs/examples/example_house_user_config.yml)
można obejrzeć lub wczytać do formularza.

## Scenariusze bezpieczeństwa

Zobacz [instrukcję „Poza domem” i „Przed snem”](SAFETY_ROUTINES.md), która
wyjaśnia wyzwalacze, dobór źródeł, włączne limity i wyniki nieocenione.

1. Otwórz **Scenariusze bezpieczeństwa** w konfiguracji i dodaj scenariusz.
   Nowy wpis jest wyłączony. Nadaj mu nazwę, np. „Przed snem”.
2. Dodaj sprawdzenia. Dla kontroli stanu wybierz encję i dokładne oczekiwane
   stany HA. Dla poboru mocy wybierz zakres liczbowy, jednostkę identyczną jak
   w źródle oraz minimum lub maksimum.
3. Dla każdej wartości wskaż dokładnie jedno źródło oryginalnego czasu
   obserwacji: encję czasu lub atrybut na źródle. Sam czas aktualizacji HA nie
   potwierdza świeżości pomiaru. Ustaw dopuszczalny wiek obserwacji.
4. Opcjonalnie dodaj warunek zastosowania z oddzielnymi stanami „sprawdź” i
   „pomiń”. Nieznany stan warunku oznacza brak możliwości oceny.
5. Wybierz opóźnienie (do 600 s) lub okno obserwacji (do 300 s). W oknie próbki
   są odczytywane co najwyżej co 5 s; kolejne pozytywne próbki wymagają nowych
   obserwacji źródła. Nie jest to potwierdzenie stanu pomiędzy próbkami.
6. Dodaj wyzwalacz zdarzenia HA lub pełnej zmiany stanu, jeśli kontrola ma
   uruchamiać się automatycznie. Ręczny przycisk działa również bez wyzwalaczy.
7. Po sprawdzeniu powiązań włącz scenariusz, zapisz konfigurację i zastosuj ją
   istniejącą procedurą restartu. Publiczne przykłady są celowo wyłączone.

Przyciski sprawdzają stan bez wykonywania czynności naprawczych. Wyzwalacz
„wychodzę” może potrzebować opóźnienia na zamknięcie drzwi. „Piec wyłączony”
powinien wskazywać precyzyjnie wybraną wielkość, np. stan palnika, a nie
domyślną interpretację całej instalacji ogrzewania.

## Pierwsze uruchomienie

1. Otwórz **Safety Home → Konfiguracja**. Przy świeżej instalacji panel pokaże
   informację o pierwszej konfiguracji. Możesz wypełnić formularz albo wybrać
   **Wczytaj user_config YAML**. Import tylko wypełnia formularz — nie zapisuje
   pliku bez Twojego potwierdzenia.
2. W polach encji wyszukaj nazwę lub identyfikator i wybierz pozycję z listy
   pobranej przez panel z Home Assistant. Strzałki zmieniają wybór, Enter go
   zatwierdza, a Escape zamyka listę. Formularz zapisuje identyfikator encji.
   Możesz też wpisać go ręcznie, także gdy encja jest chwilowo niedostępna.
   Identyfikatory obszarów sprawdź w ustawieniach obszarów Home Assistant.
   Przykładowych identyfikatorów z dokumentacji nie kopiuj w ciemno.
3. Uzupełnij sekcje poniżej, potem kliknij **Utwórz user_config.yml** albo
   **Zapisz konfigurację**. Panel sprawdzi pola i zgodność z ustawieniami
   systemowymi. Zapis zastępuje dotychczasowy prywatny plik, więc przed większą
   zmianą zachowaj jego kopię.
4. Kliknij **Uruchom ponownie aplikację** i potwierdź ostrzeżenie. Dopiero restart stosuje nową konfigurację i
   sprawdza dostępność encji. Sprawdź logi oraz stany czujników SafetyComponent.
   Nie uruchamiaj alarmów ani urządzeń wykonawczych tylko dla testu formularza.

## Podstrony konfiguracji

Formularz jest podzielony na podstrony tematyczne. Przechodzenie między nimi
zachowuje wspólny szkic; **Zapisz konfigurację** zapisuje cały dokument, nie
tylko widoczną podstronę.

## Źródła zagrożeń zewnętrznych

W **Instalacja HA** ustaw kraj i strefę czasową. Następnie w **Ogólne** wybierz
nazwany plugin albo **Wyłączone** osobno dla **Pogody**, **Oficjalnych ostrzeżeń
pogodowych** i **Jakości powietrza**. Nie ma dodatkowego wyboru domyślnego
włączenia. Współrzędne pochodzą z Home Assistant.

Formularz pokazuje tylko pola wybranego pluginu. Dla polskiego źródła IMGW są to
kody powiatów TERYT, po jednym w wierszu. Inne źródło może wymagać własnego kodu
regionu i nie prosi o polskie kody. Zmiana pluginu lub wyłączenie kategorii zachowuje
wpisane wartości do ponownego wyboru. Zmiana kraju zachowuje szkic; jeżeli wybrany
plugin nie obsługuje nowego kraju, wybierz zgodne źródło albo je wyłącz.

Zapis sprawdza cały dokument. Błąd pola lub konflikt rewizji pozostawia szkic do
poprawy. Po zmianie pliku przez inną sesję wczytaj zapisane ustawienia przyciskiem
**Odrzuć zmiany** i ponownie wprowadź potrzebne poprawki. Niepoprawny plik trzeba
poprawić do aktualnego modelu lub zastąpić zweryfikowanym szablonem.

Na stronie **Zagrożenia zewnętrzne** wyłączona kategoria jest szara z tekstem
**Wyłączone** i kreską **—** zamiast zera wykryć. Zero bieżących ostrzeżeń dotyczy
tylko świeżych kompletnych danych działającego źródła i jego zakresu. Oczekiwanie,
brak wiarygodnych danych, dane nieaktualne i nieobsługiwane zagrożenie są odrębnymi
stanami. Dostępna pogoda modelowa nie zastępuje ostrzeżeń urzędowych. Zachowane
rzeczywiste zagrożenie nadal wymaga uwagi po wyłączeniu pluginu lub restarcie.

Dla kraju **DE** można jawnie wybrać **Niemcy — źródło testowe**. Wpisz własny
identyfikator regionu testowego i wybierz scenariusz: **empty** (brak testowych
ostrzeżeń), **warning** (testowy wiatr), **unavailable** (niedostępność) albo
**stale** (dane nieaktualne). Podgląd jest stale oznaczony jako dane syntetyczne:
nie zmienia rzeczywistych alarmów, pokrycia monitorowania, powiadomień ani poleceń.

Ekran monitorowania opisuje konfigurację zastosowaną przy uruchomieniu aplikacji.
Niezapisany szkic ani zapis czekający na restart nie zmienia tego widoku.
**Zapisz konfigurację** i osobno potwierdzony restart pozostają dwiema czynnościami.

## Reset i restart instalacji

Przycisk resetu konfiguracji instalacji po potwierdzeniu zastępuje **szkic**
publicznym szablonem. Usunie z formularza Twoje encje i nadpisania, ale nie
zapisze pliku, nie zrestartuje aplikacji ani nie usunie historii testów lub
powiadomień. Uzupełnij szablon rzeczywistymi danymi przed osobnym zapisem.
Jeżeli rezygnujesz z resetu, ponownie wczytaj zapisaną konfigurację; reset
nie jest przyciskiem zastosowania samych domyślnych progów.

**Uruchom ponownie aplikację** to osobna operacja: nie kasuje danych, tylko
restartuje tę instalację SafetyComponent przez HA. Najpierw zapisz albo odrzuć
zmiany; przy niezapisanym szkicu, błędnym pliku lub pierwszej konfiguracji
przycisk jest zablokowany. Backend ponownie sprawdzi zapisany plik i jego rewizję,
a HA sprawdzi uprawnienia administratora do restartu. Monitoring i panel będą
chwilowo niedostępne. Po restarcie odśwież panel i sprawdź logi oraz stan aplikacji;
przyjęcie żądania nie jest dowodem poprawnego startu funkcji bezpieczeństwa.
Nie restartuje to całego HA ani hosta. W lokalnym podglądzie restart jest niedostępny.

## Przykład: mały dom

Fikcyjny dom ma salon, sypialnię, wejście, hol i pomieszczenie techniczne.
Poniższa kolejność odpowiada sekcjom formularza.
[Pełny plik przykładu](../docs/examples/example_house_user_config.yml) możesz
wczytać przez **Wczytaj user_config YAML**, aby obejrzeć wszystkie pola w GUI.
Sam import niczego nie zapisuje. Przed zapisem zastąp każde przykładowe
`entity_id`, `area_id`, usługę `notify/*` i kod TERYT wartościami z własnej
instalacji. Przykładowe progi nie są zaleceniem bezpieczeństwa.

[Przykład dla Berlina](../docs/examples/berlin_user_config.yml) pokazuje
instalację z prognozą i jakością powietrza Open-Meteo. Dla kraju `DE` konfiguracja
lokalizacji używa `Europe/Berlin` oraz współrzędnych ustawionych w Home Assistant.

1. W **Funkcjach i integracjach** włącz pięć komponentów domu. Wybierz język
   polski i rzeczywistą usługę powiadomień, np. własne `notify/mobile_app_*`.
2. W **Instalacji Home Assistant** wybierz `Europe/Warsaw`, kraj `PL` oraz
   czujnik temperatury zewnętrznej. W **Ogólne** uzupełnij przy IMGW własne
   czterocyfrowe kody powiatów TERYT.
   Nie wpisuj współrzędnych — aplikacja odczyta je z HA przy starcie.
3. W **Ustawieniach komponentów** przykład ustawia górny próg temperatury
   całego domu na `27 °C` i czas drzwi na `180 s`. Sypialnia ma własny próg
   `26 °C`, więc nadpisuje wartość całego domu. Brak nadpisania w salonie
   oznacza dziedziczenie `27 °C`.
4. W **Drzwiach, bramach i oknach** dodaj `LivingRoomWindow` z rolą
   **Zagrożenia zewnętrzne** oraz `EntranceDoor` z rolą **Monitoring drzwi i
   bram**. W **Pomieszczeniach** dodaj `LivingRoom` i `Bedroom`; salon
   odwołuje się do `LivingRoomWindow`. To jedno fizyczne okno, więc nie
   dodawaj drugiej kopii jego czujnika. Gdy nie ustawisz listy zagrożeń okna,
   dziedziczy ono systemowe zagrożenia domyślne.
5. W **Detektorach zagrożeń** dodaj `HallSmoke` i `UtilityLeak` z profilem
   `home_assistant_binary_alarm` z konfiguracji systemowej. Użyj go tylko,
   jeśli rzeczywiste encje dymu i zalania raportują stany zgodne z tym profilem.
6. W **Dodatkowych monitorowanych encjach** dodaj `UtilityHumidity` z
   kontrolami **Skończona liczba** i **Zakres liczbowy 0–100**. To dodatkowy
   czujnik, którego nie używa żaden z powyższych komponentów.

### Przykład wyjątku monitoringu encji

`EntranceDoor` jest już monitorowane jako zależność komponentu drzwi.
Nie dodawaj tej samej encji do **Dodatkowych monitorowanych encji**. Aby
zmienić jej kontrole, w **Wyjątkach monitoringu encji** dodaj klucz
`SafetyDoorEntranceDoor` (prefiks `SafetyDoor` i techniczny klucz otworu
`EntranceDoor`). Przykład ustawia opóźnienie wykrycia awarii na `10 s`, budżet
wykrycia na `30 s` i dozwolone stany na `on`/`off`. Te pola zmieniają sposób
oceny istniejącej zależności; **nie wyłączają jej monitorowania**. Nieznany
klucz wyjątku powoduje błąd przy starcie, a opóźnienie musi mieścić się w
budżecie wykrycia.

## Co wpisać w poszczególnych sekcjach

| Sekcja formularza | Co zrobić |
| --- | --- |
| Funkcje i integracje | Włącz tylko komponenty, dla których masz rzeczywiste źródła danych. Providery API można osobno włączać i wyłączać; ich adresy i harmonogramy są ustawieniami systemowymi. |
| Język | Wybierz polski, angielski lub niemiecki. Nazw encji nie edytuje się w tym formularzu — pochodzą z plików lokalizacji. |
| Powiadomienia | Wpisz konkretne usługi `notify/<nazwa>`, po jednej w wierszu. `notify/notify` jest niejednoznaczne. Adres po kliknięciu powinien być ścieżką w HA, np. `/`. Encja WAN i lokalne urządzenia sygnalizacji są opcjonalne. |
| Instalacja Home Assistant | Wybierz strefę czasową i podaj dwuliterowy kod kraju. Parametry źródeł, w tym kody TERYT dla IMGW, ustaw w Ogólne. Gdy używasz komponentu temperatury, wybierz czujnik temperatury zewnętrznej. Współrzędne pochodzą z HA. |
| Zdrowie systemu i konserwacja | Wskaż źródła pamięci i PSI, CPU, wolnego miejsca, temperatury hosta, kopii i aktualizacji. Urządzenia bateryjne pobierane są automatycznie; wybierz, które monitorować. Włącz potrzebne testy okresowe. Progi i interwały można nadpisać w Ustawieniach komponentów; puste pola dziedziczą defaulty. Brak źródła oznacza brak pokrycia, nie stan prawidłowy. |
| Ustawienia komponentów | Opcjonalnie zmień progi temperatury, czas drzwi/bram, czasy monitoringu, progi pogody i jakości powietrza oraz progi i harmonogramy Functional Safety. Puste pole oznacza wartość systemową pokazaną pod polem. Lista domyślnych zagrożeń i horyzont prognozy pozostają w konfiguracji systemowej. |
| Pomieszczenia | Dodaj wpis dla każdego monitorowanego pomieszczenia. Wskaż obszar HA i czujnik temperatury. Opcjonalnie wybierz otwór z sekcji „Drzwi, bramy i okna”, osłonę `cover.*` i indywidualne progi. |
| Drzwi, bramy i okna | Każdy fizyczny otwór dodaj raz: obszar, encja czujnika, przyjazna nazwa i rodzaj. W razie potrzeby dodaj znane formularzowi role „Monitoring drzwi i bram” albo „Zagrożenia zewnętrzne” i wypełnij ich pola. Obecność roli włącza dany sposób monitorowania. |
| Detektory zagrożeń | Wskaż obszar, encję, nazwę, rodzaj zagrożenia i profil detektora z systemu. Dostępne są także czujniki zalania (`water_leak`). „Rodzaj gazu” jest wymagany tylko przy gazie palnym. |
| Dodatkowe monitorowane encje | Dodawaj wyłącznie encje, których nie używają inne komponenty. Ich zależności są monitorowane automatycznie. Wpisz encję i opis; opcjonalnie ustaw czasy i kontrole zdrowia. „Wyjątki monitoringu encji” obok dotyczą już istniejących zależności komponentów. |

Przy dodawaniu czujnika zalania wybierz **Zalanie / wyciek wody** oraz encję
`binary_sensor.*`, która podaje `on` przy wykryciu wody i `off` przy stanie
suchym. Profil `home_assistant_binary_alarm` stosuj tylko po sprawdzeniu tych
stanów w swojej integracji; `unknown` i `unavailable` nie oznaczają suchości.
Po zapisaniu uruchom aplikację ponownie. Alarm jest zgłaszany jako L2 i nie
zamyka automatycznie zaworu wody. Wynik fizycznego testu czujnika można zapisać
w **Zdrowiu systemu → Testy czujników**; sam przycisk nie uruchamia testu.

## Wejścia monitoringu ogrzewania

Mapowanie wejść ogrzewania zapisuje się w prywatnym `user_config.yml`, pod
`installation.heating_systems`. Włącz `HeatingSystemMonitorComponent` tylko
po przypisaniu rzeczywistych źródeł. Każde wejście wybiera encję, opcjonalny
atrybut i mapowanie surowych stanów, np. `on`/`off` na wartości logiczne.
Profil diagnostyczny jest niezależny od producenta. Kontrole R02 i R13 korzystają
z wersjonowanych tabel kodów producenta i modelu przypisanych w profilu systemowym.
Każda instalacja przypisuje własne encje HA do tych samych ról, np.
`flow_temperature` dla temperatury czynnika na zasilaniu. Monitor przelicza
jednostki przed oceną. [Katalog sygnałów i przykładowe mapowania](<../docs/features/Heating Input Provenance.md#map-the-boiler-to-semantic-signals>).

Widok **Monitoring ogrzewania** pokazuje zapisaną kwalifikację oddzielnie od bieżącego nadzoru. Opcjonalny wpis `qualification` wiąże profil z odciskiem sprawdzonej polityki, datą przeglądu w UTC i odwołaniem do urządzenia. Dla źródła z oryginalnym czasem próbki wpis obejmuje znaczenie, maksymalny odstęp próbek i uzasadnienie niezależności. Zapisany wpis nie zastępuje odbioru instalacji.

Profil `Diagnostic` obejmuje R01, czyli utratę lub niepoprawność danych wejściowych.
Bez wpisu `qualification` działa wyłącznie R01, także gdy wybrany profil zawiera inne kontrole.
Pozostaje profilem domyślnym po aktualizacji. Osobno zweryfikowany profil może
włączyć bieżącą usterkę urządzenia (R02), brak żądania mimo potrzeby ciepła
(R03), brak odpowiedzi kotła (R04), niewystarczający wzrost temperatury zasilania
(R05), nieosiąganie wartości zadanej (R06) i informację serwisową (R13). Każda reguła
wymaga własnej polityki oraz kompletnych, świeżych danych. Dostępne są także
kontrole pompy (R07), różnicy zasilania i powrotu (R08), dostarczania ciepła do
pokoju (R09), temperatury w trybie pracy (R10), temperatury bezwzględnej (R11)
i częstych uruchomień palnika (R12). Ich progi wymagają potwierdzenia dla konkretnej
instalacji; nie mają uniwersalnych ustawień. Strona **Ogrzewanie** pokazuje
zakres kontroli i brakujące dowody również wtedy, gdy encje są dostępne.

Polityki `flow_rise` i `flow_tracking` wymagają jawnych progów, czasu rozruchu,
dopuszczalnej przerwy, okna pomiarowego, minimalnej liczby próbek i maksymalnego
odstępu między nimi. Dane muszą dotyczyć rzeczywistego grzania CO. CWU, obniżenie
nastawy ani zakończenie żądania nie kasują aktywnej usterki. Po restarcie okno
zbiera nowe pomiary, zachowując wcześniejszy alarm i całkowity czas oczekiwania.
Wspólne pola i progi opisuje [kontrakt kontroli wydajności](<../docs/features/Heating System Monitoring - Architecture.sdoc>).

`availability_only` oznacza wyłącznie dostępność odczytu. Jeśli urządzenie
dostarcza rzeczywisty czas obserwacji, można jawnie przypisać go przez
`observed_at_attribute` lub `observed_at_entity_id` z
`freshness: source_timestamp`. Czas aktualizacji encji w HA nie zastępuje
czasu pomiaru. Wartość „kocioł nieaktywny” nie oznacza niedostępnego wejścia.

Każda wielkość musi zachować własny czas obserwacji, także gdy jej wartość się
nie zmienia. Ponowna publikacja zestawu danych nie odświeża starych pomiarów.
Producent danych powinien aktualizować czas dopiero po nowym, prawidłowym
odczycie konkretnej wielkości. Techniczny opis i przykład mapowania zawiera
[kwalifikacja pochodzenia danych](<../docs/features/Heating Input Provenance.md>).

Sama aktualizacja aplikacji nie włącza nowych kontroli. Dla R03 potrzebne są
niezależnie potwierdzone: bieżąca temperatura, aktualny cel i zezwolenie na
grzanie; decyzja sterownika nie zastępuje tych danych. R04 uwzględnia ograniczony
rozruch i priorytet CWU. Kolejne wstrzymanie lub restart nie daje nowego pełnego
czasu oczekiwania. Reguły nie usuwają aktywnej usterki tylko dlatego, że żądanie
zniknęło albo obniżono temperaturę zadaną. R13 jest informacją L4 o serwisie,
nie potwierdzeniem awarii ogrzewania.

R09 wymaga fizycznego potwierdzenia próby dostarczenia ciepła do pokoju przez
`heat_delivery_active`; samo żądanie sterownika nie wystarcza. Opcjonalny
`room_inhibited` opisuje uzgodnione wstrzymanie grzania, np. wietrzenie.
R10/R11 wymagają limitów urządzenia i udokumentowanego czasu reakcji.
R12 jest informacją L4: nie pogarsza ogólnego stanu systemu. Reset licznika lub
postój kotła nie kasuje jej jako dowodu poprawy. Szczegółowe pola opisuje
[kontrakt R07–R12](<../docs/features/Heating Additional Rule Policies.md>).

Polityki, czasy kwalifikacji i dowody dopuszczenia należą do konfiguracji
systemowej. Nie zastępuj ich przykładowymi wartościami bez weryfikacji instalacji.

Dokładne pola i krótki przykład są w
[opisie konfiguracji ogrzewania](<../docs/features/Heating System Monitoring - Architecture.sdoc>)
oraz [szablonie YAML](../backend/config/user_config.example.yml).
Po zastosowaniu konfiguracji sprawdź wejścia, ich jakość i wyłączone kontrole
na stronie **Ogrzewanie**; sam dostępny odczyt nie potwierdza dostarczenia ciepła.

## Dodawanie obiektów i kontrole zdrowia

W sekcji **Zdrowie systemu i konserwacja** para pamięć/PSI musi dotyczyć
tego samego hosta HA; pojedyncze pole nie wystarczy do zapisu. Gdy chcesz
zrezygnować z tej pary, wybierz **Usuń obie encje pamięci**. WAN pozostaje
w sekcji **Powiadomienia** i jest współdzielony z diagnozą sieci. Niska bateria
urządzenia jest informacją konserwacyjną, nie dowodem awarii jego czujnika.
Na stronie **Zdrowie funkcji bezpieczeństwa** zapis wyniku testu detektora
oznacza wyłącznie potwierdzenie wykonanego ręcznie testu; przycisk nie uruchamia
czujnika i nie kasuje alarmu.

### Dysk, temperatura hosta i kopie zapasowe

1. W sekcji **Zdrowie systemu i konserwacja** wybierz encję wolnego miejsca
   na dysku i encję temperatury **hosta Home Assistant**. Nie wybieraj
   temperatury pokoju ani pamięci lub dysku przypadkowego kontenera.
2. Dla kopii zapasowych wybierz czujnik daty **ostatniej udanej kopii**.
   Ostatnia próba nie wystarcza: mogła zakończyć się błędem. Opcjonalnie wybierz
   binarną encję problemu kopii, w której `on` oznacza błąd.
3. Zapisz konfigurację i uruchom ponownie aplikację. Na stronie
   **Zdrowie funkcji bezpieczeństwa** sprawdź odczyty, jakość i stan źródeł.

Zbyt mało miejsca lub zbyt wysoka temperatura musi utrzymać się przez czas
kwalifikacji; pojedynczy skok nie daje ostrzeżenia. To przypomnienia L4,
nie dowód, że host już przestał wykonywać funkcje bezpieczeństwa.
Domyślne progi to 1024 MiB wolnego miejsca i 80 °C; powrót wymaga odpowiednio
2048 MiB i 70 °C, z osobnym czasem potwierdzenia. Są wartościami domyślnymi,
nie uniwersalnymi granicami bezpieczeństwa sprzętu.

Domyślnie kopia starsza niż 48 godzin wymaga uwagi. Nieprawidłowa lub przyszła
data oraz niedostępne źródło dają stan nieznany, nie potwierdzenie dobrej kopii.
Sukces utworzenia kopii **nie dowodzi**, że uda się ją odtworzyć. Monitoring
nie tworzy ani nie odtwarza kopii automatycznie.

### Potwierdzane testy powiadomień i odtworzenia kopii

W konfiguracji możesz włączyć przypomnienia o testach. Test odbioru
powiadomień jest domyślnie włączony, a test odtworzenia kopii — wyłączony.
Zmiana wyboru wymaga zapisu i restartu. Domyślne interwały wynoszą
30 dni dla powiadomień i 180 dni dla odtworzenia kopii.

Na stronie **Zdrowie funkcji bezpieczeństwa** odszukaj test i zapisz wynik
dopiero po jego rzeczywistym wykonaniu:

- **Powiadomienia:** potwierdź, że wiadomość rzeczywiście dotarła do
  zamierzonego odbiorcy. Samo przyjęcie przez HA lub brak błędu wysyłania
  nie wystarcza. Zapis wyniku nie wysyła wiadomości testowej.
- **Odtworzenie kopii:** wykonaj i sprawdź odtworzenie na **osobnej instalacji
  testowej**. Nie odtwarzaj działającego domowego HA dla samego przypomnienia.
  Przycisk zapisuje Twoje potwierdzenie; nie uruchamia odtworzenia.

Wybierz wynik pozytywny tylko po sprawdzeniu rezultatu; w przeciwnym razie
zapisz niepowodzenie. Brak wyniku oznacza test do wykonania, termin po
pozytywnym wyniku może stać się zaległy, a błąd odczytu historii jest stanem
nieznanym. Termin i zapisany wynik przetrwają restart. Zaległy, niewykonany
lub nieudany test daje przypomnienie L4 i nie zmienia stanu alarmów.
Panel nie uruchamia syren, urządzeń wykonawczych ani domowych automatyzacji.

W **Testach okresowych** możesz osobno wybrać **Wyślij testowe powiadomienie**
i potwierdzić wysyłkę. Wiadomość L3 trafi wyłącznie do skonfigurowanych mobilnych
odbiorców przez normalną kolejkę i ponawianie; próby zobaczysz w historii jako
`TEST`. To nie uruchamia syren i nie zapisuje zaliczonego testu. Sprawdź faktyczny
odbiór, a dopiero potem zapisz wynik. Ponowna wysyłka jest ograniczona do jednej
na 60 sekund.

W grupie **Powiadomienia** reset usuwa starą historię, liczniki, kolejkę i
potwierdzenia użytkownika. Po potwierdzeniu nadal aktywne ostrzeżenia zostaną
wysłane ponownie; mogą od razu pojawić się nowe wpisy i liczniki. Reset nie
kasuje alarmów, nie zmienia ograniczeń sygnalizacji lokalnej i nie usuwa historii
testów konserwacyjnych. Nie służy do wyciszenia aktywnego zagrożenia. Również
reset można wykonać najwyżej raz na 60 sekund.

### Odczyty i grupy diagnostyczne

Platforma, WAN, aktualizacje, baterie i postęp komponentów mają osobne,
początkowo zwinięte grupy. Rozwiń potrzebną grupę, aby zobaczyć dane źródłowe.
Wykrywanie baterii opisuje pobraną listę urządzeń, nie dodatkowy monitor.
Przy baterii porównaj ocenę z surowym odczytem encji, jednostką i czasem
ostatniego raportu lub zmiany danych. Nieaktualny procent nie dowodzi dobrej
baterii, a zmiana wartości i kolejny raport tej samej wartości to różne rzeczy.

Przy WAN czas ostatniego raportu HA jest tylko przybliżeniem ostatniej kontroli
źródła. Czas oceny SafetyFunctions nie jest czasem nowego testu Ping; ani sam
raport, ani ocena nie dowodzą wykonania nowej udanej próby połączenia.
Aktualizacje pokazują wersję zainstalowaną i najnowszą oferowaną przez źródło
HA, czas obserwacji oraz informacje o wydaniu, gdy są dostępne. Wersja Dev lub
beta nie oznacza najnowszej stabilnej; brak potwierdzonego źródła stabilnego
wydania pozostaje informacją nieznaną. Monitoring nie instaluje aktualizacji.
Najnowsze stabilne wydanie jest sprawdzane osobno w repozytorium wydawcy
na GitHubie, w tle, najwyżej raz na godzinę. Błąd odczytu nie jest dowodem,
że instalacja jest aktualna; wersja oferowana przez encję HA pozostaje
osobnym polem.

Diagnostyka detektorów (sabotaż, błąd własny, koniec żywotności) i serwis kotła
nie należą do tej sekcji. Dotychczasowe baterie i testy detektorów pozostają
bez zmian.

### Zmiana progów i harmonogramów Functional Safety

W **Ustawienia komponentów** rozwiń **Functional Safety — progi i harmonogramy**.
Pola są pogrupowane na pamięć, CPU/WAN, dysk/temperaturę oraz konserwację.
Pod każdym polem znajdziesz wartość systemową. Wpisanie liczby zastępuje ją
dla Twojej instalacji; wyczyszczenie pola przywraca dziedziczenie.
Przycisk **Przywróć domyślne ustawienia Functional Safety** usuwa wszystkie
nadpisania z formularza; zatwierdź zmianę zapisując konfigurację.

Dobieraj progi do sprzętu i obciążenia. Powrót pamięci i dysku musi być powyżej
progu alarmowego; powrót PSI, CPU i temperatury — poniżej. Formularz może przyjąć
wartości robocze, ale zapis odrzuci niespójną parę, również gdy drugą wartość
dziedziczysz z systemu. Czasy podawaj w jednostkach przy etykietach; sekundy
i dni muszą być dodatnimi liczbami całkowitymi. Test detektorów można ustawić
co 1–180 dni, nie rzadziej niż domyślnie; przestrzegaj też instrukcji urządzenia.

Po zapisaniu uruchom aplikację ponownie. Termin testu będzie liczony od
dotychczasowego wyniku, nie od zmiany interwału. Zmiana nie potwierdza wykonania
testu. Poziomy L2/L3/L4, kontrola świeżości źródeł, częstotliwość pracy monitora
i ścieżki plików pozostają systemowe i nie mają pól edycji.

### Automatyczne monitorowanie baterii

W **Zdrowiu systemu i konserwacji** lista baterii pokazuje urządzenia wykryte
w Home Assistant, ich odczyty oraz jakość danych. Nie trzeba przepisywać
wszystkich encji. Automatyczne monitorowanie jest domyślnie włączone i obejmuje
wykryte urządzenia, których nie wykluczysz.

1. Pobierz lub odśwież listę urządzeń w formularzu.
2. Przy urządzeniu, którego nie chcesz śledzić, wyłącz **Monitoruj**. Możesz
   ponownie włączyć ten sam przełącznik, aby usunąć wykluczenie.
3. Kliknij **Zapisz konfigurację**, a następnie uruchom ponownie aplikację.
   Sam przełącznik zmienia tylko formularz, nie działający monitoring.

Wykluczenie jest zapisywane według identyfikatora urządzenia HA, dlatego zmiana
nazwy urządzenia lub encji nie usuwa wyboru. Usunięcie i ponowne dodanie
urządzenia w HA może utworzyć nową tożsamość — sprawdź wtedy listę ponownie.
Backend pobiera swój zestaw urządzeń przy starcie; nowe urządzenie pojawi się
w aktywnym monitoringu dopiero po restarcie aplikacji. Odświeżenie listy w GUI
nie zmienia zestawu monitorowanego przez już uruchomiony backend.

Wykrywanie obejmuje włączone encje powiązane z urządzeniem HA: procentowe
sensory baterii i binarne sygnały niskiej baterii. Oba rodzaje odczytu jednego
urządzenia tworzą jedną informację konserwacyjną. Encje wyłączone w HA, bez
powiązania z urządzeniem albo bez właściwej klasy baterii nie są automatycznie
dodawane. Istniejące ręczne wpisy pozostają obsługiwane bez podwójnego
monitorowania ich encji; wyłączenie automatycznego wykrywania nie wyłącza tych
wpisów.

Nieudane pobranie listy oznacza brak wiarygodnych danych, a nie brak urządzeń
lub dobrą kondycję baterii. Niedostępny odczyt nie oznacza pełnej baterii.
Niska bateria pozostaje informacją L4; nie zastępuje ani nie kasuje diagnozy
niedostępnego czujnika bezpieczeństwa.

Bieżącą ocenę baterii znajdziesz w **Zdrowie systemu → Baterie**; możesz tam
wyszukiwać urządzenia, filtrować ocenę i sortować według pilności, nazwy lub
poprawnego procentu. Na tej samej stronie podzakładka **Monitorowane encje** pokazuje
zależności objęte diagnostyką SafetyComponent; jej liczba jest niezależna od
liczby monitorowanych baterii. Ogólna lista wszystkich encji HA nie jest
wyświetlana.

Dla baterii z jednoznacznym źródłem kontaktu tego samego urządzenia monitor
sprawdza `last_seen`, a nie wiek niezmieniającej się wartości procentowej.
Niepoprawny, niedostępny lub niejednoznaczny kontakt pozostawia ocenę nieznaną.
Urządzenia bez źródła kontaktu zachowują sprawdzanie wieku raportu baterii.
Limit świeżości jest własnością konfiguracji systemowej, domyślnie 24 godziny.

W sekcjach zasobów wpisz **Nowy identyfikator**, np. `LivingRoom` albo
`EntranceDoor`, i kliknij **+ Dodaj obiekt**. Identyfikator jest techniczną,
stałą nazwą wpisu w formacie PascalCase, a nie tłumaczoną nazwą wyświetlaną.
Nowy wpis zawiera od razu wymagane pola właściwego typu. Rozwiń go, aby je
uzupełnić; wszystkie wpisy są początkowo zwinięte.

**+ Dodaj pole** pokazuje tylko pola dozwolone dla tego rodzaju obiektu.
Formularz nadaje im właściwe nazwy i typy: tekst, liczba, wybór, Tak/Nie lub
lista. Nie wpisuje się kluczy YAML ani JSON. Pola opcjonalne można usunąć
przyciskiem **Usuń ustawienie**. Na liście użyj **+ Dodaj element** i uzupełnij
każdy wiersz. Pole spoza znanego schematu jest oznaczone jako nieobsługiwane;
możesz je usunąć z formularza przed zapisem.

„Kontrole zdrowia” pozwalają dobrać aktualność danych, wymaganą wartość,
dozwolone stany, skończoną liczbę, zakres liczbowy i tempo zmian. Dodawaj
tylko kontrole, dla których znasz znaczenie stanu lub atrybutu encji. Przy
zakresie podaj co najmniej jedną granicę. Czasy kontroli muszą mieścić się w
budżecie wykrycia. Szczegółowe ograniczenia walidacji są w
[kontrakcie modelu](<../docs/features/Configuration Model - Architecture.sdoc>).

## Wartości systemowe, nazwy i prywatność

Wartości domyślne i ich uzasadnienie opisuje
[konfiguracja systemowa](<../docs/reference/System Configuration.md>). Puste
ustawienie komponentu dziedziczy wartość systemową, a ustawienie pojedynczego
pomieszczenia lub otworu ma pierwszeństwo przed ustawieniem całej instalacji.
Usunięcie nadpisania może więc zmienić ocenę zagrożenia — sprawdź wynik po
zapisie i restarcie.

Nazwy ogólne są w publicznych plikach lokalizacji. Jeżeli potrzebujesz
prywatnej nazwy konkretnej encji, umieść ją poza `user_config.yml`, w pliku
`locales/pl.yml` w prywatnym katalogu konfiguracji aplikacji (odpowiednio
`en.yml` lub `de.yml` dla wybranego języka). Przykład zawartości:

```yaml
entity_name.sensor.safety_app_health: Stan bezpieczeństwa
```

Plik przyjmuje tylko wpisy `entity_name.<entity_id>: <nazwa>`. Nazwy prywatne
mają pierwszeństwo przed ogólnymi i są wczytywane po restarcie aplikacji.
Nie umieszczaj prawdziwego `user_config.yml` ani prywatnych plików lokalizacji
w publicznym repozytorium: mogą ujawniać topologię domu i odbiorców powiadomień.
