# Årsskiftet for nasjonale satser

Forbruksavgift, Enova-påslag, mva, strømstøtteterskel og Norgespris gjelder ett kalenderår om gangen og står i `const.py` med én linje per år. Denne siden er rutinen for å få neste års satser inn før nyttår. Nettselskapenes tariffer følger [vedlikehold av satser](satsvedlikehold.md#oppdatere-priser) og drift-vakten mot fri-nettleie, ikke denne rutinen.

Satsene slås opp på datoen forbruket gjelder. En versjon med neste års satser kan derfor slippes i desember uten at desemberforbruket regnes med dem.

## Gangen gjennom året

| Når | Hva skjer | Hva gjøres |
| --- | --- | --- |
| Oktober | Statsbudsjettet legges fram. | Ingenting føres inn. Et forslag er ikke en vedtatt sats. |
| Fra 1. november | Kalendervakten begynner å kontrollere neste år. | Følg med på kildene i tabellen under. |
| Desember | Stortinget vedtar budsjettet og avgiftene. Forskriftsendringer kunngjøres på Lovdata. | Før inn hver sats når den er fastsatt i kilden, og slipp en versjon før nyttår hvis det går. |
| 1. januar | Det nye året begynner. | Mangler noe, ser brukerne det, se [hva brukeren ser](#hva-brukeren-ser). Før inn og slipp så snart satsen er fastsatt. |
| Februar | Januarfakturaen kommer. | Kontroller den mot de nye satsene med [prosedyren for en ny fakturamåned](fakturaer/neste-maaned-prosedyre.md). |

## Kilde per sats

| Sats | Tabell i `const.py` | Oppslag | Kilde |
| --- | --- | --- | --- |
| Forbruksavgift | `_NASJONALE_AVGIFTER_PER_AAR` | `nasjonale_avgifter_kjent` | Stortingets avgiftsvedtak, gjengitt per år på [skatteetaten.no](https://www.skatteetaten.no/satser/elektrisk-kraft/) |
| Enova-påslag | `_NASJONALE_AVGIFTER_PER_AAR` | `nasjonale_avgifter_kjent` | [Forskrift om Energifondet § 3](https://lovdata.no/dokument/SF/forskrift/2001-12-10-1377) |
| Mva | `_NASJONALE_AVGIFTER_PER_AAR` | `nasjonale_avgifter_kjent` | Alminnelig sats, Stortingets vedtak om merverdiavgift, gjengitt på [skatteetaten.no](https://www.skatteetaten.no/satser/merverdiavgift/) |
| Strømstøtteterskel | `_STROMSTOTTE_TERSKEL_EKS_MVA_PER_AAR` | `stromstotte_terskel_kjent` | [Forskrift om strømstønad § 5](https://lovdata.no/dokument/SF/forskrift/2025-09-08-1791) |
| Norgespris | `_NORGESPRIS_EKS_MVA_PER_AAR` | `get_norgespris_eks_mva_ved` | [Forskrift om Norgespris § 10](https://lovdata.no/dokument/SF/forskrift/2025-09-08-1790) |

Forbruksavgift, Enova-påslag og mva står i samme tabell, så et år er ført først når alle tre er kjent. Begge forskriftene gjelder til 31. desember 2029 (§ 2 i hver). Kalendervakten kontrollerer ikke strømstøtteterskel og Norgespris for senere år, og sier fra fra 1. november 2028 om at sluttåret nærmer seg.

## Nasjonale avgifter fra 1. januar 2027

Stortinget vedtok 14. desember 2026 en alminnelig elavgift på **7,32 øre/kWh** og en alminnelig mva.-sats på **25 %**. [Voteringsresultatet i sak 200450](https://data.stortinget.no/eksport/voteringer?sakid=200450) viser at votering 28972 ble vedtatt. [Teksten det ble stemt over](https://data.stortinget.no/eksport/voteringsforslag?voteringid=28972) angir elavgiften i A XXI § 2 og mva. i A VI § 2. [Forskrift om Energifondet § 3](https://lovdata.no/dokument/SF/forskrift/2001-12-10-1377) angir et påslag på **1 øre/kWh** for husholdninger.

Energidepartementet fastsatte 15. desember 2026 satsene for de to støtteordningene. [Endringsforskriften om strømstønad](https://lovdata.no/dokument/LTI/forskrift/2026-12-15-2909) setter terskelen i § 5 til **79 øre/kWh** eks. mva. for forbruk i 2027. Stønadsgraden er fortsatt 90 prosent og taket 5000 kWh per måned. [Endringsforskriften om Norgespris](https://lovdata.no/dokument/LTI/forskrift/2026-12-15-2868) setter referanseprisen i § 10 til **45 øre/kWh** eks. mva. for 2027. Forbrukstakene i § 13 er uendret, og bestilling til og med 20. januar gjelder fra 1. januar (§ 5).

Satsene følger forbruksdatoen. For strøm brukt i desember 2026 gjelder fortsatt 7,13 øre/kWh i alminnelig elavgift, 77 øre i terskel og 40 øre i Norgespris, også når målerstanden kommer i januar.

## Slik føres et nytt år inn

1. Les satsen i kilden. Den føres inn når den er fastsatt der, ikke når den er foreslått.
2. Legg til én linje for året i hver tabell, med kilde-URL og virkningsdato i kommentaren ved siden av.
3. Hev `SATSER_GJELDER_AAR` når satsene i `const.py` og nettselskapenes tariffer i `dso.py` er kontrollert for året. Konstanten brukes bare til udaterte katalogoppslag. Reparasjonsvarselet følger de daterte satsene.
4. Fjern året fra `VENTER_PAA_VEDTAK` i `scripts/sjekk_aarssatser.py` hvis det står der. Kalendervakten lister oppføringer som ikke trengs lenger.
5. Kjør kontrollene under og skriv et punkt i endringsloggen etter [utgivelsesrutinene](release-notes.md).

### Kontroller før commit

```bash
python3 scripts/sjekk_aarssatser.py
python3 scripts/sjekk_aarssatser.py --dato 2027-01-02
just oppdater-testpakke-aar
just test
```

Kalendervakten skal vise året som ført. `just test` kjører hele suiten med fakturareplayet, som er kravet når `const.py` endres. Tester som bruker det nye året som eksempel på et år uten sats, feiler når året føres inn, og skal flyttes til et senere år. Endres også `dso.py`, kjør i tillegg drift-vakten mot fri-nettleie, se [domeneregler](domain-rules.md#endre-satser).

### Når satsen ikke er vedtatt ennå

Har kilden ikke satsen ennå, kan året stå i `VENTER_PAA_VEDTAK` med hvor vedtaket skal leses og en utløpsdato:

```python
VENTER_PAA_VEDTAK: tuple[Venter, ...] = (
    Venter(
        sats="stromstotte_terskel",
        aar=2028,
        vedtak="https://lovdata.no/dokument/SF/forskrift/2025-09-08-1791",
        gyldig_til=date(2028, 1, 1),
    ),
)
```

Oppføringen er et vitnemål om at kilden er lest og satsen ikke står der. Den demper kalendervakten i november og desember. Fra 1. januar i året demper den ingenting, for da regner brukerne uten satsen, og etter `gyldig_til` heller ikke før. `sats` er navnet satsen har i `SATSER` i scriptet.

## Kalendervakten

`scripts/sjekk_aarssatser.py` spør oppslagene i `const.py` om året finnes. Det kontrollerer alltid året som går, og fra 1. november også neste år. Hver sats får én av tre tilstander:

- **ført**: året står i tabellen.
- **venter**: året mangler, men har en gyldig oppføring i `VENTER_PAA_VEDTAK`.
- **mangler**: året mangler uten oppføring, eller oppføringen har løpt ut.

«Mangler» er en feil. «Venter» er en feil fra 1. januar i året. Exit-koden er 1 ved feil og 0 ellers. Rapporten viser kilden for hver sats som mangler eller venter.

```bash
python3 scripts/sjekk_aarssatser.py --dato 2026-12-05
```

Rapporten lister også unntak i `KJENTE_AVVIK` i drift-vakten mot fri-nettleie som løper ut innen 30 dager, se [kjente avvik har utløpsdato](satsvedlikehold.md#kjente-avvik-har-utløpsdato). Det og merknaden om sluttåret endrer ikke exit-koden.

Workflowen `.github/workflows/aarssatser-sjekk.yml` kjører vakten hver mandag. Ved feil åpner eller oppdaterer den én sak med etiketten `aarssatser`, med det som mangler og lenker til kildene, og jobben feiler. Første kjøring der alt er ført, lukker saken. En manuell kjøring med egen dato rører ikke saken.

## Hva brukeren ser

Med neste års satser installert før nyttår endres ingenting. Desember regnes med årets satser.

Ved oppstart og daglig klokken 00.05 sjekker Strømkalkulator årets satser. Hvis noe mangler, viser **Reparasjoner** i Home Assistant hvilke satser som mangler og hva det betyr for beregningene.

- Mangler avgiftssatsene eller terskelen for strømstøtte, brukes siste kjente verdi for det som mangler. Det tilhørende attributtet `avgifter_sats_kjent` eller `stromstotte_sats_kjent` er `false`.
- Mangler satsen for Norgespris, vises berørte beløp som ukjente og `norgespris_sats_kjent` er `false`. Varselet nevner bare Norgespris hvis et påslått anlegg har registrert en avtale for året.

Når du installerer en oppdatering med nye satser, endres varselet til å vise det som fortsatt mangler. Det forsvinner automatisk når alle relevante satser er på plass. Se [strømstøtte](sensorer.md#strømstøtte) og [Norgespris](sensorer.md#norgespris) i sensoroversikten.
