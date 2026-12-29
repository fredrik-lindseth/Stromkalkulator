# Årsskiftet for nasjonale satser

Forbruksavgift, Enova-påslag, mva, strømstøtteterskel og Norgespris står i `const.py` med én linje per år. Neste års linjer føres inn når satsene er vedtatt, og bør være ute i en versjon før nyttår. Satsene slås opp på datoen forbruket gjelder, så desember regnes ikke med januarsatser.

Nettselskapenes tariffer har [sin egen rutine](satsvedlikehold.md#oppdatere-priser).

## Gangen gjennom året

| Når | Hva skjer | Hva gjøres |
| --- | --- | --- |
| Oktober | Statsbudsjettet legges fram. | Ingenting. Et forslag er ikke en vedtatt sats. |
| Fra 1. november | Kalendervakten begynner å kontrollere neste år. | Følg med på kildene i tabellen under. |
| Desember | Stortinget vedtar budsjettet og avgiftene. Forskriftsendringer kunngjøres på Lovdata. | Før inn hver sats når den er fastsatt, og slipp en versjon før nyttår hvis det går. |
| 1. januar | Det nye året begynner. | Mangler noe, [får brukerne et varsel](#hva-brukeren-ser). Før inn og slipp så snart satsen er fastsatt. |
| Februar | Januarfakturaen kommer. | Kontroller den mot de nye satsene med [prosedyren for en ny fakturamåned](fakturaer/neste-maaned-prosedyre.md). |

## Kilde per sats

| Sats | Tabell i `const.py` | Oppslag | Kilde |
| --- | --- | --- | --- |
| Forbruksavgift | `_NASJONALE_AVGIFTER_PER_AAR` | `nasjonale_avgifter_kjent` | Stortingets avgiftsvedtak, gjengitt per år på [skatteetaten.no](https://www.skatteetaten.no/satser/elektrisk-kraft/) |
| Enova-påslag | `_NASJONALE_AVGIFTER_PER_AAR` | `nasjonale_avgifter_kjent` | [Forskrift om Energifondet § 3](https://lovdata.no/dokument/SF/forskrift/2001-12-10-1377) |
| Mva | `_NASJONALE_AVGIFTER_PER_AAR` | `nasjonale_avgifter_kjent` | Alminnelig sats, Stortingets vedtak om merverdiavgift, gjengitt på [skatteetaten.no](https://www.skatteetaten.no/satser/merverdiavgift/) |
| Strømstøtteterskel | `_STROMSTOTTE_TERSKEL_EKS_MVA_PER_AAR` | `stromstotte_terskel_kjent` | [Forskrift om strømstønad § 5](https://lovdata.no/dokument/SF/forskrift/2025-09-08-1791) |
| Norgespris | `_NORGESPRIS_EKS_MVA_PER_AAR` | `get_norgespris_eks_mva_ved` | [Forskrift om Norgespris § 10](https://lovdata.no/dokument/SF/forskrift/2025-09-08-1790) |

Forbruksavgift, Enova-påslag og mva står i samme tabell, så et år er ført først når alle tre er kjent. Strømstøtten og Norgespris gjelder til 31. desember 2029.[^sluttaar] Fra 1. november 2028 minner kalendervakten om det.

## Nasjonale avgifter fra 1. januar 2027

Stortinget vedtok 14. desember 2026 en alminnelig elavgift på **7,32 øre/kWh** og en alminnelig mva-sats på **25 %**.[^vedtak] Enova-påslaget for husholdninger er **1 øre/kWh**.[^enova]

Energidepartementet fastsatte 15. desember 2026 satsene for de to støtteordningene. Terskelen for strømstøtte er **79 øre/kWh** eks. mva i 2027. Stønadsgraden er fortsatt 90 prosent og taket 5000 kWh per måned.[^stonad] Norgespris er **45 øre/kWh** eks. mva. Forbrukstakene er uendret, og bestilling til og med 20. januar gjelder fra 1. januar.[^norgespris]

For strøm brukt i desember 2026 gjelder fortsatt 7,13 øre/kWh i alminnelig elavgift, 77 øre i terskel og 40 øre i Norgespris, også når målerstanden kommer i januar.

## Slik føres et nytt år inn

1. Les satsen i kilden og se at den er fastsatt, ikke bare foreslått.
2. Legg til én linje for året i hver tabell, med kilde-URL og virkningsdato i kommentaren ved siden av.
3. Hev `SATSER_GJELDER_AAR` når satsene i `const.py` og nettselskapenes tariffer i `dso.py` er kontrollert for året. Konstanten brukes bare til oppslag uten dato og påvirker ikke reparasjonsvarselet.
4. Fjern året fra `VENTER_PAA_VEDTAK` i `scripts/sjekk_aarssatser.py` hvis det står der.
5. Kjør kontrollene under og skriv et punkt i endringsloggen etter [utgivelsesrutinene](release-notes.md).

### Kontroller før commit

```bash
python3 scripts/sjekk_aarssatser.py
python3 scripts/sjekk_aarssatser.py --dato 2027-01-02
just oppdater-testpakke-aar
just test
```

Kalendervakten skal vise året som ført. Tester som bruker det nye året som eksempel på et år uten sats, feiler nå og flyttes til et senere år. Er også `dso.py` endret, kjører du [drift-vakten](satsvedlikehold.md#drift-vakten-mot-fri-nettleie) i tillegg.

### Når satsen ikke er vedtatt ennå

Har du lest kilden og satsen ikke står der, kan året føres i `VENTER_PAA_VEDTAK` med en lenke og en utløpsdato. `sats` er navnet satsen har i `SATSER` i scriptet.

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

Oppføringen demper kalendervakten i november og desember, men ikke etter `gyldig_til` og aldri fra 1. januar i året, for da regner brukerne uten satsen.

## Kalendervakten

`scripts/sjekk_aarssatser.py` kontrollerer året som går, og fra 1. november også neste år. Hver sats får én av tre tilstander, og ved feil er exit-koden 1:

- **ført**: året står i tabellen.
- **venter**: året mangler, men har en gyldig oppføring i `VENTER_PAA_VEDTAK`. Feil fra 1. januar i året.
- **mangler**: året mangler uten gyldig oppføring. Alltid feil.

```bash
python3 scripts/sjekk_aarssatser.py --dato 2026-12-05
```

Rapporten minner også om unntak i [`KJENTE_AVVIK`](satsvedlikehold.md#kjente-avvik-har-utløpsdato) som løper ut innen 30 dager, uten at det endrer exit-koden.

Workflowen `.github/workflows/aarssatser-sjekk.yml` kjører vakten hver mandag. Ved feil åpner eller oppdaterer den en sak med etiketten `aarssatser`, som lukkes når alt er ført. En manuell kjøring med egen dato rører ikke saken.

## Hva brukeren ser

Er satsene på plass før nyttår, merker brukeren ingenting. Strømkalkulator sjekker årets satser ved oppstart og daglig klokken 00.05, og **Reparasjoner** i Home Assistant viser hvilke som mangler og hva det betyr.

- Mangler avgiftssatsene eller terskelen for strømstøtte, brukes siste kjente verdi, og `avgifter_sats_kjent` eller `stromstotte_sats_kjent` er `false`.
- Mangler satsen for Norgespris, vises berørte beløp som ukjente og `norgespris_sats_kjent` er `false`. Varselet nevner bare Norgespris hvis et påslått anlegg har registrert en avtale for året.

Varselet forsvinner når en oppdatering med de manglende satsene er installert.

[^sluttaar]: § 2 i [forskrift om strømstønad](https://lovdata.no/dokument/SF/forskrift/2025-09-08-1791)
    og § 2 i [forskrift om Norgespris](https://lovdata.no/dokument/SF/forskrift/2025-09-08-1790).

[^vedtak]: [Voteringsresultatet i sak 200450](https://data.stortinget.no/eksport/voteringer?sakid=200450)
    viser at votering 28972 ble vedtatt. [Teksten det ble stemt over](https://data.stortinget.no/eksport/voteringsforslag?voteringid=28972)
    har elavgiften i A XXI § 2 og mva i A VI § 2.

[^enova]: [Forskrift om Energifondet § 3.](https://lovdata.no/dokument/SF/forskrift/2001-12-10-1377)

[^stonad]: [Endringsforskriften om strømstønad](https://lovdata.no/dokument/LTI/forskrift/2026-12-15-2909)
    setter terskelen i § 5.

[^norgespris]: [Endringsforskriften om Norgespris](https://lovdata.no/dokument/LTI/forskrift/2026-12-15-2868)
    setter referanseprisen i § 10. Forbrukstakene står i § 13 og bestillingsfristen i
    § 5.
