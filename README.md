# JobRadar

Lokalni modularni monolit za praćenje karijernih stranica. Koristi Python 3.13, Django 5.2 LTS, DRF, PostgreSQL, Celery, Redis i Celery Beat. Interfejs je napravljen uz Django Templates, Bootstrap 5 i HTMX. Scraper zadržava Playwright i BeautifulSoup ekstrakciju iz Local_scraping-a. Pydantic proverava podatke pre upisa, a HTTPX služi za Compose proveru web servisa.

## Pokretanje

Prvo pokretanje ili izgradnja nove verzije nakon izmene koda:

    docker compose up -d --build --wait

Posle restarta računara, ako su Docker slike već lokalno dostupne, pokreni postojeću verziju:

    docker compose up -d --no-build --pull never --wait
    docker compose ps

Komanda koristi postojeće slike. Izmene koda ulaze u Docker verziju pri sledećem uspešnom buildu.

Ako build stane pri preuzimanju `node:24-slim` uz grešku povezivanja na `production.cloudfront.docker.com:443`, Docker Desktop u tom trenutku nema pristup CDN-u Docker Huba. U lokalnom okruženju preuzimanje je ranije prošlo preko **NordVPN Srbija**. Posle povezivanja ponovi komandu za build. Dok preuzimanje ne radi, možeš nastaviti sa postojećim lokalnim slikama.

Docker portal koristi port iz `JOBRADAR_PORT` u `.env` fajlu. Na ovoj mašini je to http://127.0.0.1:8767/. Podrazumevani port bez tog podešavanja je `8766`.

Bootstrap i HTMX se učitavaju sa CDN-a. REST API izlaže paginirane liste na /api/jobs/ i /api/sources/. Portal omogućava pretragu, filter po datumu i kategoriji i pregled statusa izvora.

Za uređivanje kompanija, izvora i pravila u /admin/ napravi lokalnog administratora:

    docker compose exec web python manage.py createsuperuser

Worker proverava izvore koji čekaju današnju proveru pri pokretanju. Celery Beat proverava aktivne izvore u **05:00 po vremenu u Beogradu**, dok Compose radi. Provera pojedinačnog izvora:

    docker compose exec worker xvfb-run -a python manage.py check_careers --company "Bosch Srbija" --force

## Postojeći podaci

Compose montira susedni folder ../Local_scraping samo za čitanje. Ako je na drugoj adresi, kopiraj .env.example u .env i podesi LOCAL_SCRAPING_DIR. Web servis automatski primenjuje migracije i uvozi osnovnu i proširenu listu, Playwright pravila, registar i istorijske careers JSON izveštaje. Dodatni kandidati iz proširene liste podrazumevano su isključeni za dnevnu proveru. Uvoz pamti datum prvog pronalaska iz izveštaja ili koristi poslednju poznatu proveru za oglase koji postoje samo u registru. Ponovni uvoz je bez duplikata i čuva podešavanja već uređena u bazi.

    docker compose exec web python manage.py import_legacy /legacy --include-discovered

Izvorni Windows zadaci su nezavisni. Karijerni podaci se čuvaju u lokalnom PostgreSQL volumenu, dok izvorni izveštaji ostaju u Local_scraping-u. Infostud je još u izvornom projektu.

## Razvoj i testiranje

    uv sync --locked
    $env:JOBRADAR_SQLITE = '1'
    uv run pytest
    uv run ruff check .

SQLite režim može poslužiti i za lokalni pregled bez Docker-a:

    uv run python manage.py migrate
    uv run python manage.py import_legacy ../Local_scraping --include-discovered
    uv run python manage.py runserver 127.0.0.1:8766

Za lokalnu proveru izvora instaliraj browser sa uv run playwright install chromium. Dnevna provera u ovom režimu nije automatska.

## SCSS i lokalni watcher

Izvorni stilovi su u scss/. Glavni fajl je scss/portal.scss, a parcijalni
fajlovi pocinju donjom crtom i ukljucuju se preko Sass direktive @use.

    npm.cmd ci
    npm.cmd run css:watch

Pokreni watcher u posebnom terminalu pored Django servera. Kada sacuvas
SCSS, watcher ponovo kompajlira CSS. Osvezi stranicu da vidis promenu.
Za jednokratnu kompilaciju koristi npm.cmd run css:build.
Na Linuxu i macOS-u koristi npm umesto npm.cmd.

Django servira generisani CSS kroz staticfiles. Docker ga kompajlira
tokom izgradnje slike. Za promene SCSS-a u pokrenutom Docker portalu
ponovo izgradi web servis komandom docker compose up -d --build web.
