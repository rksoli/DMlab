# DMlab – Devizakitettség és esedékes fizetések

A demo élő EKB-árfolyamokkal értékeli át az importőr nyitott mintaszámláit.

## Helyi kipróbálás

1. A klónozás után indítsd el a Dockert. Docker Compose v2 és internetkapcsolat szükséges.
2. A repository gyökeréből futtasd:

   ```sh
   docker compose up --build -d
   ```

3. Várd meg a parancs végét. A Compose megvárja az adatbetöltést és az elemzést, majd elindítja az API-t.
4. Nyisd meg a [dashboardot](http://127.0.0.1:8000/dashboard) vagy a [Swagger UI-t](http://127.0.0.1:8000/docs). Ha az API még indul, frissíts pár másodperc múlva.
5. Leállításhoz futtasd a `docker compose down` parancsot. A PostgreSQL volume megőrzi az adatokat.

Ellenőrzött API-példa a `2026-12-01`-i [7 napos fizetési lista](http://127.0.0.1:8000/payments/upcoming?valuation_date=2026-12-01&window_days=7). A mintafutásban 6 sort adott.

Ha az indítás elakad, az állapotot a `docker compose ps -a`, a betöltés és az elemzés logját a `docker compose logs ingestion analytics` mutatja. A demo a Compose alapértékeivel fut. Ha a 8000-es host port foglalt, állíts be másik `API_PORT` értéket a gyökér `.env` fájljában, és használd azt a fenti URL-ekben. [Compose-konfiguráció](compose.yaml)

## Felépítés és deployment

Az ingestion, az analytics és a FastAPI külön service ugyanabban a monorepo-ban, közös [uv lockfile-lal](uv.lock). A közös PostgreSQL és a külön schema-k egyszerűsítik a helyi indítást és az adatátadást.

Éles deploymenthez a container image-ek registrybe kerülnének. Privát PostgreSQL, SQL migration, secret manager, egymás után ütemezett ingestion és analytics job, valamint HTTPS mögötti API szükséges.
