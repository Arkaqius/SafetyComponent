# Ogrzewanie

Widok **Ogrzewanie** pokazuje, jakie etapy pracy instalacji są obserwowane, jakie dane dotarły i które alarmy nadal wymagają sprawdzenia. Monitoring zgłasza obserwacje i zalecenia. Obsługa kotła, pompy i nastaw pozostaje w dotychczasowym sterowniku.

## Odczytywanie stanu

- **Faza pracy** opisuje obserwowany stan instalacji, np. rozruch albo podgrzewanie CWU.
- **Stan monitoringu** opisuje dostępność danych potrzebnych do oceny. Wiek odczytu jest podawany tylko wtedy, gdy źródło publikuje czas wykonania próbki.
- **Pokrycie** pokazuje, które ścieżki mają dane i dowody kwalifikacji. Bez zapisanej kwalifikacji instalacja nadal nadzoruje dostępność i jakość wejść, a kontrole pracy ogrzewania pozostają wyłączone. Częściowe pokrycie może towarzyszyć prawidłowej pracy nadzoru źródeł.
- **Zachowany alarm** dotyczy wcześniej wykrytego problemu, który nadal wymaga potwierdzenia poprawy. Może pozostać widoczny po restarcie i po usunięciu źródła lub całej instalacji z konfiguracji.

Szczegóły kontroli pokazują pomiar, bieżący cel, cel odniesienia i czas oceny, gdy dane są dostępne. Wartość **Nieznane** oznacza brak podstaw do podania liczby. Potwierdzenie komunikatu nie jest potwierdzeniem poprawy warunków ogrzewania.

Po utracie połączenia albo w trakcie ponownego uruchomienia alarm może pozostać widoczny jako ostatni zapamiętany stan. Bieżące wartości wracają po odebraniu danych z aktualnego uruchomienia systemu.

W szczegółach alarmu można przejrzeć zarejestrowane próby powiadomienia dla tego incydentu. Status **Wysłano do HA** oznacza, że Home Assistant przyjął zgłoszenie. Odbiór na telefonie pozostaje niepotwierdzony.

## Konfiguracja

Instalacje i ich powiązania zapisuje się w `installation.heating_systems`. W **Konfiguracja → Monitoring ogrzewania** można poprawić selektory istniejących źródeł i dodać dowody kwalifikacji. Przed zastosowaniem zmian sprawdź znaczenie sygnału, jednostkę, oryginalny czas próbki oraz informacje o obiegu i niezależności źródeł. Szczegóły pól opisuje [konfiguracja wejść ogrzewania](CONFIGURATION.md#wejścia-monitoringu-ogrzewania).
