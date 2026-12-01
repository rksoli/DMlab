# Devizakitettség – feladat cél és technikai döntések

## Business probléma

**A feladat**: Arra kerestema választ, hogy egy importőr nyitott devizaszámláinak forintértéke mennyit változott a kiállításuk óta. A mintaszámlák értékét valós EKB-árfolyamokkal számolom ki a kiállítás és az értékelés napjára, így látszik, mennyivel kerülne többe vagy kevesebbe forintban a kifizetés.

## Technikai döntések

- **Közös PostgreSQL.** Egy adatbázist választottam, hogy egyszerű legyen a helyi indítás és az adatátadás. Az ingestion és az analytics a saját sémájába ír, az analytics view-kon keresztül olvassa a betöltött adatokat, az API pedig csak az eredménytáblákat olvashatja.
- **Három külön szolgáltatás.** Az adatbetöltést, a számításokat és az API-t külön szolgáltatásba tettem. Egy repóban tartom őket, közös uv workspace-szel és egy `uv.lock` fájllal.
- **Inkrementális árfolyambetöltés.** Az első betöltés letölti a beállított időszakot, utána pénznemenként az utolsó eltárolt jegyzés utáni adatokat kéri le. A betöltés újrafuttatható, és a pénznem–dátum kulcs megakadályozza a duplikált árfolyamsorokat.
- **Közös eredmények az API-ban és a dashboardon.** Az analytics elmenti az értékelés eredményeit, az API pedig ezekből szolgálja ki a lekérdezéseket. A dashboard ugyanazokat az API-válaszokat használja, és minden blokkban ugyanazt az értékelési dátumot mutatja.
- **Árfolyam kiválasztása.** A kiállítás és az értékelés napjához is az adott napon vagy előtte elérhető utolsó árfolyamot használom. Így egy hétvégi számlához jellemzően a pénteki árfolyam kerül.