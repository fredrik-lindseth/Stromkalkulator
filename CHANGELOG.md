# Changelog

Format basert på [Keep a Changelog](https://keepachangelog.com/en/1.0.0/) og [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Ikke sluppet]

### Lagt til

- Oppsettet foreslår spotpris fra Nord Pool og målere fra Energy eller Tibber Pulse når det er tydelig hvilke som er riktige. <!--kort-->
- Sjekk at forslagene gjelder anlegget ditt. [Slik velges de.](docs/input-sensorer.md#felt-som-er-fylt-ut-på-forhånd)

### Endret

- Du må velge nettselskap når du legger til et anlegg. Før var BKK valgt på forhånd. <!--kort-->
- Anlegg du alt har satt opp, beholder nettselskapet og sensorene sine.

### Fikset

- Varslene i **Reparasjoner** om egendefinert energiledd og prissensor uten enhet viser teksten før du bekrefter. Før ble de lukket for godt med en gang du åpnet dem. <!--kort-->
- Har du egendefinert energiledd og alt har åpnet varselet, kommer det ikke tilbake for satsene du har nå. Sjekk satsene mot prislisten fra nettselskapet ditt.
- Oppgraderer du fra en versjon før 0.55 med Skiakernett, følger målingene med over til Vevig.
- Har du Alut eller Netera, må du velge hovedsikring selv i oppsettet. Før sto den første i listen valgt på forhånd. <!--kort-->
- Sjekk at hovedsikringen du har valgt, stemmer med fakturaen. Den bestemmer fastleddet.

### Verifisert

- `quality_scale.yaml` viser hvilke av kvalitetsreglene i Home Assistant integrasjonen oppfyller, og hva som mangler. Det er vår egen vurdering, ikke en godkjenning.

## [1.22.0]

### Dette må du gjøre selv

- Hadde du Norgespris i 2026? Den slås av i Strømkalkulator 1. januar. Vil du ha den i 2027, bestiller du på nytt på Elhub Min side fra 5. januar og registrerer avtalen under **Configure**. [Slik gjør du det](docs/beregninger.md#norgespris-fra-2027).
- Bestiller du 5.–20. januar, velger du **Gjelder fra 1. januar**. Fram til du har registrert avtalen, regner Strømkalkulator med strømstøtte hvis du har rett på den. Etterpå regnes januar om.

### Lagt til

- Fra 1. januar 2027 bruker Strømkalkulator 45 øre/kWh for Norgespris og 79 øre/kWh som terskel for strømstøtte. Begge beløpene er før mva. <!--kort-->
- Med 25 % mva. blir [Norgespris](docs/beregninger.md#norgespris) 56,25 øre/kWh og [terskelen for strømstøtte](docs/beregninger.md#strømstøtte) 98,75 øre/kWh. Desemberforbruk regnes med satsene for 2026, også når målingen kommer i januar.
- Er avgiftene bakt inn i energileddet på fakturaen, viser fakturarapporten nå dag og natt med avgifter hver for seg. Det gjelder fra den første måneden som starter etter oppdateringen.
- Endrer nettselskapet måten fastleddet beregnes på midt i en måned, viser fakturarapporten hvilken metode som gjelder for hver periode.
- Loggen i Home Assistant sier fra én gang når en måler slutter å levere, og én gang når den er tilbake.
- Utgivelsen har attestasjonen som en egen fil, så du kan [kontrollere ZIP-en](SECURITY.md#verifiser-en-utgivelse) uten å logge inn på GitHub.

### Endret

- Fra 1. januar oppdateres nettleien automatisk for flere nettselskaper. [Se hvilke priser som endres](docs/satsendringer.md#januar-2027). <!--kort-->
- Har du Tinfos, øker fastleddet fra 1. januar. Prisene er [hentet fra NVE](docs/satsendringer.md#tinfos-fra-nyttår), fordi Tinfos ikke publiserer dem. Metoden for å velge kapasitetstrinn er fortsatt ukjent, så beløpet er et anslag.
- Har du Enida, oppdateres nettleien [fra 1. februar 2027](docs/satsendringer.md#februar-2027). Energileddet øker, og det samme gjør fastleddet fra 5 kW og oppover.
- Har du lagt inn energileddet selv, beholder du satsene dine. Sjekk dem mot prislisten fra nettselskapet ditt.
- Har du Klive, kan estimatet bli for lavt i januar. Den varslede prisøkningen er ennå ikke med i denne versjonen. <!--kort-->
- [Klive har varslet økt nettleie fra 1. januar](https://klive.no/aktuelt/nye-nettleiepriser-fra-1-januar-2027/). Sjekk [prislisten](https://klive.no/har-strom/nettleiepriser/) når du sammenligner med fakturaen.
- Hvis en nasjonal sats mangler ved årsskiftet, viser **Reparasjoner** hvilken sats det gjelder og hvordan det påvirker beløpene dine. <!--kort-->
- Du får bare varsel om manglende Norgespris hvis et aktivt anlegg har avtale for året. Varselet forsvinner når de relevante [satsene](docs/aarsskifte.md#hva-brukeren-ser) er på plass.
- Slår du av et anlegg, skjules varslene for det i **Reparasjoner**. Det krever Home Assistant 2026.11 eller nyere.
- Enhetene fra Strømkalkulator er merket som tjenester i Home Assistant. Navn og sensorer er som før.
- **Strøm**-siden følger bakgrunnen i temaet ditt når temaet setter en egen bakgrunn for sidene.

### Fikset

- Bruker du Tibber Pulse? Velg **Forbruk siste måler** (**Last meter consumption**) som energimåler. Har du valgt døgn- eller timeforbruk, viser **Reparasjoner** hvordan du bytter. <!--kort-->
- Oppsettet stopper valg av døgn- og timetellere fra den innebygde Tibber-integrasjonen. [Slik bytter du sensor](docs/input-sensorer.md#tibber-pulse). Byttet gjelder nye målinger. Rapportert av @jaknudsen i [#86](https://github.com/fredrik-lindseth/Stromkalkulator/issues/86).
- Når målerstanden går ned eller øker uvanlig mye, får du egne råd for hvert tilfelle og ser hvilken sensor du bør sjekke i **Historikk**. <!--kort-->
- Har du Tinfos, er fastleddet og energileddet rettet til [prisene for 2026](docs/satsendringer.md#tinfos-i-2026). Oppdaterer du før nyttår, regnes fastleddet for hele desember med de rettede prisene. Avsluttede måneder og forbruk som alt er regnet ut, beholder de gamle prisene.
- For Haringnett er energileddet rettet fra [1. august 2026](docs/satsendringer.md#haringnett-fra-august-2026). [Prislisten for 2027](https://www.haringnett.no/s/Nett_Tariffhefte_01_01_2027_Haringnett.pdf) dekker privatkunder til og med 25 kW. Over grensen vises fastleddet som ukjent.
- Energy i Home Assistant 2026.12 foreslår ikke lenger forbrukssensorene som egne målere når du bruker samme energimåler i Energy og Strømkalkulator. <!--kort-->
- Får du fortsatt forslag om forbrukssensorene? Velg samlet målerstand både i Energy og som energimåler i Strømkalkulator. Med Tibber Pulse heter den **Forbruk siste måler**, og på Pow-U slutter den på `_tpi`. Vil du ikke bytte, velger du **Dismiss**. Legger du til forslagene, telles strømmen to ganger. [Se hvordan forslagene virker.](docs/sensorer.md#forslag-til-målere)
- Feltene for nettselskap og mva. på spotprisen har fått hjelpetekst i alle steg av oppsettet. Hjelpetekstene for mva., energimåler og egne kapasitetstrinn er enklere å følge.
- På telefoner med hakk eller hjemindikator får **Strøm**-siden riktig luft øverst og nederst. I Home Assistant 2026.8 og nyere ble luften lagt til to ganger, og i de eldste støttede versjonene kunne toppen havne under hakket.
- Oppsettet og **Reparasjoner** viser energileddet med avgiftene for inneværende år. Før var de låst til satsene for 2026. Beregningene brukte riktige satser hele tiden.
- Viser effektmåleren en umulig høy verdi, logges det én gang og ikke hvert minutt.
- Får ikke **Strøm**-siden hentet data, står feilen på språket ditt. Det gjør også feilen når lagrede data ikke lar seg flytte, men i eldre versjoner som Home Assistant 2025.1 er den fortsatt på engelsk.
- På mobil viser **Vis poster** igjen pilen som sier at du kan åpne den.
- Etter en oppgradering henter nettleseren den nye utgaven av **Strøm**-siden. Før kunne den vise den gamle en stund.

### Dokumentert

- [Sikkerhetssiden](SECURITY.md) sier hva Strømkalkulator har tilgang til, hva du må stole på, og hvordan du sjekker koden selv. Sårbarheter kan nå meldes privat på GitHub.
- [Alle innstillingene](docs/innstillinger.md) er samlet på én side, sammen med hvordan du fjerner Strømkalkulator.
- [Energy Dashboard](docs/sensorer.md#energy-dashboard) forklarer hvordan du unngår å regne med fastleddet to ganger når Home Assistant får faste kostnader.

### Verifisert

- Kontrollen mot [fri-nettleie](https://github.com/kraftsystemet/fri-nettleie) følger nå [Area Netts felles prisliste](https://www.area.no/om-oss/nyheter/ny-nettleie-fra-1-januar-2027) for bolig og hytte fra 1. januar. For 2026 kontrolleres boligprisene fortsatt per område.

## [1.21.0]

### Lagt til

- Den nye **Strøm**-siden vises automatisk i sidemenyen. Se hva én kWh koster nå med nettleie og avgifter. <!--kort-->
- Se hva nettleien ligger an til å bli denne måneden og hvor mye neste kapasitetstrinn koster ekstra. <!--kort-->
- Bruk **Fakturakontroll** til å sjekke forrige måneds nettleiefaktura post for post. <!--kort-->
- **Strømstøtte eller Norgespris?** Sammenlign begge med ditt eget forbruk og se hvor mange kroner det skilte. <!--kort-->
- Bestiller du Norgespris 5.–20. januar 2027, velger du **Gjelder fra 1. januar**.
- [Energidepartementet har utvidet fristen](https://www.regjeringen.no/no/aktuelt/regjeringen-utvider-pameldingsfristen-for-norgespris/id3197219/). **Gjelder fra nå** blir tilgjengelig 21. januar 2027.
- [Area Nett](https://www.area.no/kunde-og-nettleie/priser-og-nettleie/) får samme tariff for bolig og hytte i alle tre områder fra 1. januar 2027. Sommertariffen gjelder fra mai til september.
- Bruker du den innebygde Nord Pool-integrasjonen? Du får varsel i **Reparasjoner** hvis mva.-valget er feil. <!--kort-->
- Velg **Vis poster** under **I dag** eller **Hittil i måneden** for å se hvordan strøm, energiledd og fastledd gir beløpet i oversikten.
- **Datakvalitet** viser hvor mye av forbruket som er beregnet fra effektmålinger når målegrunnlaget er kjent. Endrer du mva.-valget for spotpris, får du et forbehold ved berørte beløp.
- Velg **Vis prisledd** under **Pris nå med nettleie** for å se strømpris, energiledd og avgifter per kWh. Fastleddet vises separat.
- **Datakvalitet** viser hvor mange timer som har måledata og hvor mange kWh som mangler spotpris, også for tidligere måneder med lagret historikk.
- Har du flere anlegg, velger du anlegg øverst i [Strøm-panelet](README.md#bruk). Eksisterende dashbord beholdes. Panelet krever lesetilgang til alle entiteter. Påslag og abonnement hos strømleverandøren kommer i tillegg til beløpene som vises.
- Hvis panelet bruker siste kjente spotpris, ser du hvor gammel den er. Panelet varsler om hull i prishistorikken først når timen er avsluttet.
- Små prishull vises under **Datakvalitet** og ved berørte beløp uten eget varsel. Grensen er høyst 0,5 % av månedens forbruk og høyst 5 kWh.
- Mangler det spotpriser, viser panelet Norgespris-kompensasjonen som et foreløpig delbeløp eller «Ukjent». Byttet du til Norgespris midt i måneden, skjules kompensasjonen for den måneden fordi eldre summer kan inneholde timer før avtalestart.
- Sensoren **Norgespris besparelse** viser forbruk uten pris og med delvis prisdekning i attributtene `kwh_uten_pris` og `kwh_delvis_pris`. [Se eksempler på kort til eget dashbord](docs/dashboard-eksempler.md#strøm-i-hverdagen).

### Endret

- Strømkalkulator skriver mindre til disk, særlig når måleren oppdateres ofte. <!--kort-->
- Avsluttede døgn lagres i et eget timearkiv. Målerstand og priser lagres like ofte som før. Ved manuell [sikkerhetskopiering og gjenoppretting](docs/development.md#sikkerhetskopi-og-gjenoppretting-av-ett-anlegg) må hovedfil og arkivfiler høre sammen.
- [Satsene ved årsskiftet](docs/aarsskifte.md#hva-brukeren-ser) er delvis på plass. Denne versjonen mangler Norgespris og strømstøtteterskel for 2027. Fra nyttår vises berørte Norgespris-beløp som ukjente, og strømstøtte beregnes med sist kjente terskel.
- [Forbruksavgiften](docs/aarsskifte.md#nasjonale-avgifter-fra-1-januar-2027) går fra 7,13 til 7,32 øre/kWh før mva. fra 1. januar 2027 der avgiften gjelder.
- Flere nettselskaper får nye nettleiesatser fra 1. januar 2027. For Everket gjelder nye satser fra 1. november 2026. <!--kort-->
- Januarendringene gjelder Area Nett, Arva, Elvia, Etna Nett, Glitre Nett, KE Nett, Lnett, Nettselskapet, Noranett Hadsel, Norgesnett (Glitre Nett), Rakkestad Energi og Straumnett.

### Fikset

- Ved oppgradering fra eldre oppsett kontrollerer Strømkalkulator at målerhistorikken er lagret på det nye stedet før den gamle filen fjernes.
- Ved omstart husker Strømkalkulator den første målerstanden, tidspunktet for siste avlesning selv om telleren sto stille, og et mulig tellerfall som venter på neste avlesning.
- Hvis energimåleren er forsinket når Home Assistant starter på nytt, beholder Strømkalkulator opptil ett døgn med innleste priser før den pågående timen.
- Hvis spotprisen korrigeres i løpet av et kvarter, blir den nye prisen nå lagret med én gang.
- En delvis bokført time ved siste målerstand beholdes også med prisene sine. Ved lengre utfall kan en omstart gi hull i [prisgrunnlaget](docs/input-sensorer.md).
- Månedsanslaget kunne bli svært høyt rett etter midnatt den første i måneden. Nå beregnes anslaget med samme tidspunkt som kostnadene.
- Registrerer du Norgespris i etterkant, regnes strømstøtte, kraftkostnad, besparelse og kompensasjon om fra avtalestart for denne og forrige måned. Mangler timegrunnlaget for omregningen, vises berørte beløp som ukjente.
- Fakturakontrollen viser foreløpige beløp mens den venter på siste målerstand, selv om alle timene har måledata.
- Ved månedsskiftet føres manglende priser og avvist forbruk på riktig måned selv om energimåleren ennå ikke har meldt ny stand.
- [Kapasitetsvarselet](docs/sensorer.md#kapasitet) viser hva neste trinn koster ekstra per måned. Ved tariffbytte sammenlignes begge trinnene med dagens satser.
- «Test: Forrige måned nettleie beregning» tar nå med avgiftene. Før kunne testen vise FEIL selv om nettleien stemte. Bruker du [testpakken](packages/stromkalkulator_test.yaml), kopier den til Home Assistant på nytt for å få rettingen.

### Verifisert

- [Lagringstesten](docs/testing.md#ekte-home-assistant) bekreftet at målinger og beløp ble bevart både ved hyppige oppdateringer og lange målerutfall.
- Hvis timearkivet mangler eller er skadet, beholder Strømkalkulator målerstanden og kjente nettleieposter. Berørte beløp vises som ukjente, og du får beskjed under **Reparasjoner**.

## [1.20.0]

### Fikset

- Et kortvarig fall i energitelleren regnes ikke lenger som forbruk. Før kunne det gi en for høy effekttopp og feil kapasitetstrinn resten av måneden. <!--kort-->
- Forbruk fra tiden Home Assistant har vært nede, regnes med i stedet for å bli forkastet. <!--kort-->
- Estimert månedskostnad regnes fra tiden som er gått i måneden, og blir ikke lenger for lav de første dagene. <!--kort-->
- Et sensorhikk der energitelleren faller og kommer tilbake, bokføres ikke lenger som forbruk. Før kunne ett slikt minutt gi en døgnmaks på flere titalls kW og feil kapasitetstrinn resten av måneden.
- Forbruk fra lang nedetid beholdes. Mer enn 100 kWh siden forrige avlesning forkastes nå bare når telleren ikke kan ha levert det på den tiden, over 500 kW i snitt. Før ble hele forbruket fra for eksempel 30 timer nede forkastet.
- Små fall i tellerstanden gir ikke lenger reparasjonsvarsel. Varselet kommer når måleren teller videre fra den lave standen, som ved målerbytte.
- En omstart midt i timen endrer ikke lenger timeprisen. Med en måler som bare melder på hel time kunne timen få prisen fra siste kvarter i stedet for snittet av alle fire. Kvarterprisene lagres nå med en gang, og alt lagres når Home Assistant stopper eller integrasjonen lastes på nytt.
- Estimert månedskostnad regnes fra tiden som er gått, ikke fra datoen. Før ble den variable delen halvert like etter midnatt den 2. De første seks timene av måneden regnes som seks timer, så én times forbruk ikke ganges opp til en hel måned. [Se beregningen](docs/beregninger.md#månedlige-kostnadssensorer).
- Testpakken i `packages/stromkalkulator_test.yaml` slår opp terskel, avgifter og helligdager på året. Før viste den FEIL på bevegelige helligdager etter 2026 og når en ny årssats ble ført. Et år uten vedtatt sats vises som SATS MANGLER. Kopier pakken til Home Assistant på nytt.
- Fakturainventaret krever nå hver måned testene avspiller. De eldre månedskontrollene for oktober og november 2026 og hendelsesavspillingen for november 2026 sto ikke som obligatoriske: de ble kjørt og avstemt i testene, men et testbevis der de var hoppet over eller valgt bort, ville blitt godkjent av releaseporten. Hendelsesavspillingen for oktober var alt obligatorisk.
- `just sjekk-testpakke` kjører i unit-miljøet med pyyaml fra låsefilen. Før stoppet den på `import yaml` når systemets Python ikke hadde pyyaml. Den nye `just oppdater-testpakke-aar` skriver satsene og helligdagene i testpakken fra `const.py`. [Se testveiledningen](docs/testing.md#live-tester-i-home-assistant).
- Varselet om at en lagret energileddsats avviker fra nettselskapets prisliste sjekkes nå hver natt. Tar en ny tariff over mens Home Assistant kjører, kommer varselet samme natt, og et varsel som ikke lenger gjelder, forsvinner. Før ble det bare sjekket ved oppstart og når innstillingene ble endret.
- Testpakkens «Test: Tariff korrekt» viser ikke lenger FEIL når nettselskapet har en annen dag/natt-regel enn 06-22 med helg og helligdag som natt, som BKK, der 24. og 31. desember er natt hele døgnet. Testpakken leser regelen fra Tariff-sensoren, også når en ny tariff flytter dagvinduet. Oppgrader integrasjonen først, og kopier deretter pakken til Home Assistant på nytt. Legges pakken ut først, viser testen REGEL MANGLER.
- BKKs nettleie fra 1. januar 2027 er lagt inn. Dagpris gjelder hverdager 08-20 i stedet for 06-22, med natt, helg og helligdager som lavpris. Energileddet er 39,68 øre/kWh dag og 15,68 øre/kWh natt uten avgifter, og kapasitetstrinnene går fra 200 til 9000 kr/mnd inkl. mva. BKKs priser forutsetter at forbruksavgiften i statsbudsjettforslaget vedtas. Tariffen slår inn av seg selv fra midnatt 1. januar, og desember 2026 regnes med dagens tariff.

### Lagt til

- Attributtene `stromstotte_sats_kjent` og `avgifter_sats_kjent` er `false` når strømstøtten eller avgiftene er regnet med fjorårets sats fordi årets ikke er lagt inn ennå. [Se sensorene](docs/sensorer.md#strømstøtte).
- Nettselskapslisten kan ha tariffversjoner som gjelder fra en dato, og tariffen som gjelder på en dato slås opp i ett felles oppslag. Energileddet, dag/natt-tiden og fastleddet følger tariffen som gjelder på datoen. [Slik legges en tariff fra en dato inn](docs/satsvedlikehold.md#tariff-som-gjelder-fra-en-dato).
- Forrige måned arkiverer nå grunnlaget en fakturakontroll trenger: fastledd-metoden og effektgrunnlaget, toppene metoden bruker med dato og time, valgt sikringsrad, satsene uten mva og avgifter og om en av dem byttet i måneden, og datakvaliteten da måneden ble lukket. Feltene står i diagnostikken. Måneder lukket før oppgraderingen har ikke grunnlaget. [Se avregningskontrakten](docs/kontrakter/avregning.md#forrige-måneds-verifiseringsgrunnlag).
- `scripts/satsforslag.py` gjør avvik mot fri-nettleie om til forslag til nye tall i dso.py, med gammel og ny verdi per felt, råverdien fra fri-nettleie, gyldighet, kilder og commit-SHA. Fastleddet regnes eksakt fra årspris til månedspris med mva på tariffens dato og foreslås med øre, og en forskjell som bare er avrunding blir ikke et forslag. Filene fra fri-nettleie kontrolleres før de kan bli forslag, og utdata er deterministisk JSON. Vaktens rapport og exit-koder er uendret.
- `scripts/dso_skriver.py` fører et forslag fra `scripts/satsforslag.py` inn i dso.py: en ny tariff legges inn som ny tariffversjon nederst i nettselskapets liste, og en retting bytter bare tallet på stedet og melder kommentaren på linjen. Fra forslaget skrives bare tall, datoer og referansen til fri-nettleie med commit-SHA i `forslag_fra`, aldri kilden eller kontrollert-datoen. Før noe skrives, kontrollerer skriveren at filen parser, at katalogen bare har den tilsiktede endringen, at diffen holder seg inne i oppføringen, at ruff format er fornøyd og at en ny kjøring ikke endrer noe. Et forslag som endrer antall kapasitetstrinn avvises med egen exit-kode, fordi det må føres inn for hånd, og ekstra helligdager som føres videre til en ny tariff, merkes for bekreftelse. Retter skriveren tall i en tariffversjon, fjernes `kontrollert` og `forslag_fra` settes til commiten rettingen kom fra, så versjonen må kontrolleres på nytt. `scripts/generer_kapasitetstrinn.py` er fjernet.
- Den ukentlige sjekken mot fri-nettleie åpner en pull request per nettselskap og gyldighetsdato når et avvik kan uttrykkes som nye tall i dso.py, med gammel og ny verdi per felt, lenke til nettselskapets prisside og til fri-nettleie-filen på commiten, merknadene fra skriveren og en sjekkliste for kontrollen. En ny tariffversjon, og en versjon der jobben har rettet tall, er rød til `kontrollert` og prislistens https-adresse i `kilde` er ført inn, og en retting i toppnivået åpnes som utkast. Det en PR ikke kan uttrykke, går fortsatt til pris-drift-issuet, nå med grunnen, og en sats-PR som har stått åpen i tre uker, gjør jobben rød hver uke til den er merget eller lukket. PR-delen bruker en GitHub App med bare Contents og Pull requests, satt opp med secretene `SATS_PR_APP_CLIENT_ID` og `SATS_PR_APP_PRIVATE_KEY` ([oppsett](docs/satsvedlikehold.md#appen-til-sats-pr-ene)), og står stille uten den. En merget sats-PR når brukerne først med neste release.
- Tariff-sensoren viser regelen i nettselskapets tariff for dagens dato i attributtene `dag_start_time`, `dag_slutt_time`, `helg_som_natt` og `helligdager_ekstra`, og `dag_periode` og `natt_periode` beskriver den samme regelen. [Se sensorene](docs/sensorer.md#energiledd).

### Endret

- Nettleiesatser som gjelder fra en dato, slår inn av seg selv den datoen. <!--kort-->
- BKKs tariff fra 1. januar 2027 er lagt inn, med dagpris 08-20 på hverdager. <!--kort-->
- **Lag fakturaverifiserings-rapport** viser beregnet beløp per nettleielinje, så rapporten kan holdes rett mot fakturaen. <!--kort-->
- Forbruksavgift, Enova-avgift og mva følger datoen forbruket gjelder. En oppdatering med neste års avgifter, installert i desember, endrer ikke beløpene for desember.
- Energileddet og dag/natt-tiden følger nettselskapets tariff på timens dato. Bytter nettselskapet sats, tidsvindu eller helgeregel fra en dato, får timen før midnatt den gamle tariffen og timen etter den nye, også etter en omstart og for forbruk som kommer inn etter månedsskiftet. Satsvarselet og katalogtallet i innstillingene viser tariffen som gjelder i dag, og Energiledd-sensoren viser `tariff_gjelder_fra` og `neste_tariff` når nettselskapet har en tariff fra en dato. [Se avregningskontrakten](docs/kontrakter/avregning.md#c9-nettselskapets-tariff-hører-til-intervallets-lokale-dato).
- Fastleddet følger nettselskapets tariff for fakturamåneden. En tariff fra den 1. gjelder hele måneden, også når oppdateringen er installert før den gjelder, og en måned som alt er lukket, regnes ikke om når nettselskapslisten endres. Starter en tariff midt i måneden, deles månedens fastledd etter antall dager med hver tariff. Det er en antakelse, for ingen faktura i arkivet viser hvordan et slikt bytte avregnes. Mva i fastleddet følger fakturamåneden, og `neste_tariff` på Energiledd-sensoren viser også dagtiden og fastleddet i den nye tariffen. Fakturarapporten viser hvordan fastleddet er delt når tariffen byttet i måneden, og varselet om manglende sikringsvalg kommer når en tariff med sikringsbasert fastledd tar over, ikke først ved neste omstart. [Se avregningskontrakten](docs/kontrakter/avregning.md#tariffen-for-fakturamåneden).
- **Lag fakturaverifiserings-rapport** viser beregnet beløp for hver nettleielinje ved siden av tomme kolonner for fakturaens beløp og sats, effekttoppene med dato og time etter nettselskapets fastledd-metode, satsene med og uten mva og avgifter, og datakvaliteten for måneden. Satser som ikke var bekreftet for året er merket, og måneder lukket før oppgraderingen sier at grunnlaget mangler. Dato og time for toppene følger med når du deler rapporten. Mangler målinger eller spotpris for deler av måneden, står det på linjen i stedet for et beløp som ser fullstendig ut. [Se veiledningen](docs/fakturaer/verifiser-din-faktura.md).
- CI kjører unit-testene i deler, én for hver referansemåned og én for resten, og setter resultatene sammen til ett testbevis. Jobben tar dermed like lang tid uansett hvor mange fakturamåneder som avstemmes. Releaseporten krever fortsatt alle månedene for samme commit: mangler en del, eller er en måned rød eller hoppet over, lages det ikke noe bevis. [Se testbevisene](docs/testing.md#testbevis-fra-fakturaavstemmingen).
- Testdekningen måles med `sys.monitoring`. Månedsavspillingene tok to til tre ganger så lang tid med den gamle målingen.
- Oppslaget av åpne og sist lukkede timer bygger ikke lenger alle månedens timer ved hver oppdatering. Tallene er de samme.
- En tariffversjon må ha https-adressen til nettselskapets egen prisliste i `kilde` for at testene skal bestå. Satsjobbens referanse til fri-nettleie står i det nye feltet `forslag_fra` og godtas ikke som kilde, så en sats-PR er rød til både kontrolldatoen og prislistens adresse er ført inn. [Slik legges en tariff fra en dato inn](docs/satsvedlikehold.md#tariff-som-gjelder-fra-en-dato).
- Vakten mot fri-nettleie sammenligner nå også tariffer fri-nettleie har lagt inn før de gjelder, og melder dem som avvik med en gang i stedet for først når de har trådt i kraft. Tariffversjoner i dso.py fra og med forrige måned sammenlignes hver for seg, og dagvinduet sammenlignes alltid, med 06-22 når tariffen ikke har satt det. En oppføring i dso.py med et manglende felt eller et felt av feil type gir én rad som ufullstendig i stedet for å stoppe kjøringen. `scripts/satsforslag.py` sier om et forslag er en ny tariffversjon eller en retting, tar med dagvinduet og helgeregelen når de endres, og merker fastledd med øre der katalogen har hele kroner, fordi prislisten avgjør hvordan beløpet skal stå.
- Testene som sjekker at katalogens tariff gjelder, går gjennom nettselskapslisten eller passerer nyttår 2027, prøver tariffen som gjelder på testens dato, også hver tariffversjon, i stedet for toppnivået eller BKKs ekte tall. En ny tariffversjon i dso.py, eller datoen den trer i kraft, feller dem ikke lenger, og en vakt kjører dem med syntetiske versjoner før og etter dagens dato.

### Verifisert

- Elvia august 2026 er kontrollert mot faktura og målte Elhub-timer. <!--kort-->
- Elvia august 2026 er kontrollert mot faktura og 744 målte Elhub-timer. Forbruk, dag/natt-fordeling, effekttopper og kapasitetstrinn treffer, og energileddene avviker med ett øre per linje. Strømstøtten er ikke etterregnet. [Rapport](docs/fakturaer/elvia-august-2026.md).

### Dokumentert

- Margin til neste trinn er beskrevet som avstanden fra snittet av månedens tre høyeste døgnmakser til neste trinngrense, ikke hva inneværende time tåler.
- Laststyring mot kapasitetstrinn er Effektvakts område. Valg av kjøretidspunkt og prisoptimalisering hører til egne automasjoner. [Se begrensningene](docs/begrensninger.md#strømavtale-og-laststyring).
- Rutinen for neste års avgifter, strømstøtteterskel og Norgespris står i [årsskiftet for nasjonale satser](docs/aarsskifte.md), med kilde per sats. En ukentlig kalendervakt sier fra fra 1. november om satser som mangler for neste år.
- Satstabellene for avgifter, strømstøtte og Norgespris har én tabell eller rad per år, og en test holder dem i takt med satsene integrasjonen regner med. [Se avgiftene](docs/beregninger.md#offentlige-avgifter).
- [Kontroller nettleiefakturaen](docs/fakturaer/verifiser-din-faktura.md) går gjennom rapporten seksjon for seksjon og sier hva hver linje holdes mot på fakturaen, også når avgiftene er bakt inn i energileddet. [Bidra med en faktura](docs/fakturaer/bidra-med-faktura.md) beskriver fakturaen, timeverdiene fra Elhub og rapporten som tre deler, hva som skal sladdes i hver og hvordan de sendes inn. De to første krever ikke Home Assistant.

## [1.19.0]

### Dette må du gjøre selv

- Fra 5. januar 2027 kan du bestille Norgespris for 2027 på Elhub Min side. Etter bestilling registrerer du avtalens startdato i innstillingene for Strømkalkulator. Bestiller du 5.–14. januar, velg **Gjelder fra 1. januar**. [Se oppsettet](docs/beregninger.md#norgespris-fra-2027).

### Endret

- Strømkalkulator deaktiverer Norgespris for 2026 ved nyttår. Uten en registrert avtale for 2027 beregnes strømstøtte for husholdninger som har rett på den. <!--kort-->
- Norgespris-beløp for 2027 vises som ukjente fram til den vedtatte satsen er lagt inn. <!--kort-->
- Norgespris-satsen følger forbruksdatoen. Korrigerer du januar etter månedsskiftet, oppdateres Forrige måned og fakturarapporten. [Se omregning av januar](docs/begrensninger.md#omregning-av-januar).
- Lokal commit- og push-kontroll bruker hurtigtester og kvalitetskontroll. Hele fakturareplayet er fortsatt obligatorisk før release, og kan kjøres lokalt med `just test`.
- Hver referansemåned avspilles én gang per testkjøring. Kontrollene deler uforanderlige resultater med uendrede avviksgrenser.
- Full fakturakontroll skriver numeriske resultater, datakontrollsummer og kjøremiljø til JSON, JUnit og logg. Et eget inventar stopper kontrollen hvis obligatoriske tester mangler eller hoppes over.
- Nye releaser lagrer fakturabevis som `domain-evidence.zip` før publisering. Vedlegget kontrolleres mot kandidatens commit og leses tilbake fra GitHub.
- Dokumentasjonsvakten kontrollerer private referanser, personlige arbeidsformuleringer og lokale lenker i hurtigtesten og CI.

### Lagt til

- Januarbeløpene regnes om fra lagrede målinger hvis du registrerer Norgespris etter at avtalen har begynt. Fakturarapporten viser om deler av januar mangler målinger eller priser. <!--kort-->

### Fikset

- Oppdaterte tariffer for KE Nett (fra 1. oktober) og Modalen Kraftlag (fra 1. november). <!--kort-->
- Oppdaterte tariffer for Linea og R-Nett fra 1. desember. <!--kort-->

### Verifisert

- BKK november 2026 er kontrollert mot faktura, Elhub og endelige spotpriser. Norgespris-beløpet avviker med 0,0055 kr, og alle 720 timer er målt. [Rapport](docs/fakturaer/bkk-november-2026.md).

### Dokumentert

- Lagt til et [«Pris nå»-kort](docs/dashboard-eksempler.md#pris-nå) som viser strømpris og energiledd uten kapasitetsledd. <!--kort-->
- Presisert skriverreglene for release-noter: korte, konkrete brukerendringer i HACS og tekniske detaljer i full endringslogg.

## [1.18.2]

### Fikset

- Oppdaterte oktober- og novembertariffer for Asker, Barents, Etna, Føie, Glitre, Kystnett, Midtnett, tidligere Norgesnett og Romsdalsnett. Takk til @Swoop86 for Glitre-rapporten ([#25](https://github.com/fredrik-lindseth/Stromkalkulator/issues/25)). <!--kort-->
- Kapasitetstrinn beholder ørepriser gjennom beregning, lagring og omstart. <!--kort-->
- Midtnett og Areas tre områder bruker fritidsboligens fastleddtabell når denne boligtypen er valgt, også ved fast bosted. <!--kort-->
- Asker, Midtnett og tidligere Norgesnett følger klokkestyrt dag-/nattariff også i helger og på helligdager. <!--kort-->
- Fastledd og tilhørende totaler vises som ukjent over 25 kW hos Etna og fra 75 kW hos Nettselskapet, der vi mangler kildebekreftede trinn. <!--kort-->
- Lagring i innstillingene starter også anlegg som har feilet ved oppstart. Endringer gir én omlasting; uendret lagring lar anlegg som kjører, fortsette. <!--kort-->
- Norgespris under forbrukstaket bokføres også uten spotpris. Sammenligninger viser fortsatt at prisgrunnlaget mangler. <!--kort-->
- Eksportinntekt bruker prisen fra kvarteret energien ble levert i. Ved prishull viser inntekt og nettokostnad kjent delbeløp, med prisdekning i attributtene. <!--kort-->
- Omstart bevarer månedens historiske forbruk og summer for manglende og delvis prisdekning. <!--kort-->
- Forsinkede avlesninger retter også forrige måneds topptimer, kapasitetstrinn og fastledd med den månedens tariffer. Eldre månedsarkiv uten tariffgrunnlag beholder sitt lagrede fastledd. <!--kort-->
- Nettokostnad vises som ukjent når fastleddet er ukjent. Forrige måneds fastledd og nettleie vises også som ukjent når sikringsvalget mangler. <!--kort-->

### Verifisert

- BKK oktober 2026 er kontrollert mot faktura, Elhub og endelige spotpriser. Norgespris-beløpet avviker med 0,0025 kr. Kontrollen dekker vintertid og én estimert forbrukstime. [Rapport](docs/fakturaer/bkk-oktober-2026.md).

### Endret

- Fakturaverktøyene bruker absolutte avviksgrenser, bevarer Elhub-kvalitet og sorterer vintertidstimene etter faktisk tidspunkt.
- Med eksportsensor skrives lagringsfilen bare når en eksportpris endres eller energi bokføres.
- Rekonfigurering er tilpasset Home Assistants kommende krav uten å heve minimumsversjonen.
- Integrasjonsmanifestet har kategorien `energy.energy_prices`, og Hassfest bruker Home Assistants standardaction.
- Testmiljøet for nyeste Home Assistant bruker 2026.10.4 i både HA-testene og Docker-testlabben.
- Satsvakten mot fri-nettleie støtter tidsavgrensede unntak for manglende fritidstabeller. Areas tre områder har unntak fram til 2027-tariffene.
- GitHub Actions-jobbene bruker Ubuntu 24.04.
- Merkevarebildene og bildegeneratoren bruker `custom_components/stromkalkulator/brand/`.

### Dokumentert

- Samlet veiledningene i en [dokumentasjonsoversikt](docs/README.md), med egne emner for måledata, prisgrunnlag og fakturakontroll.
- Presisert ansvarsområdet: nettleie og offentlige støtteordninger. Strømleverandørens avtalevilkår og påslag ligger utenfor.
- Beskrevet uthenting fra Elhub og tilgang via Maskinporten i [Elhub-veiledningen](docs/research/maaling/elhub-api.md).
- Oppdatert dashboard- og varseleksempler for kapasitetsmargin og måleproblemer, med støtte for både eldre og nyere Home Assistant.
- Samstemt norske og engelske sensorbeskrivelser og Home Assistant-varsler med regnskapsberegningene og datakvaliteten.
- Beskrevet Neteras valgfrie sesongavtale og avgrenset tariff- og eksportberegningene til det kildegrunnlaget støtter.

## [1.18.1]

### Fikset

- Fikset falskt varsel om frossen energimåler ved solcelleeksport. Krever konfigurert eksportmåler. Takk til @Swoop86 ([#20](https://github.com/fredrik-lindseth/Stromkalkulator/issues/20)). <!--kort-->
- Rettet månedsfordelingen av forsinket forbruk og strømeksport, med tilhørende kostnader og inntekter. <!--kort-->

### Verifisert

- Fakturareplay er kontrollert mot Elvia august og BKK september 2026, med oppdaterte timeverdier og prisfixturer.

## [1.18.0]

### Fikset

- **Forrige måneds nettleie leser nå de bokførte kronebeløpene fra månedsarkivet.** Tidligere regnet sensoren energileddet på nytt med siste sats i måneden, som ga feil når en sats endret seg underveis. En måned som allerede var arkivert før denne oppdateringen vises som ukjent, fordi de bokførte delbeløpene ikke fantes da; neste månedsskifte lager et komplett arkiv. <!--kort-->

### Lagt til

- **Diagnostikknedlastingen viser nå anonymisert avregningsgrunnlag og datakvalitet for de siste intervallene, slik at beregninger kan etterprøves.** Den inneholder ikke full forbrukshistorikk eller rå identifikatorer. <!--kort-->

## [1.17.0]

### Fikset

- **Månedskostnaden bruker nå samme kroneakkumulator som fakturareplayet.** Fakturareplayet og nettleiesubtotalen har truffet, men denne ene sensoren hadde fortsatt en egen vei som ganget fastleddet med forbruket. Den legger nå til månedsandelen av fastleddet, slik den bokførte kostnaden gjør. I replay av BKK-månedene mai–juli 2026 falt sensoren 64 til 145 kroner; utslaget hos deg avhenger av forbruk og kapasitetstrinn. Dagskostnaden er rettet på samme måte. Historiske statistikkverdier beregnes ikke på nytt. Se [revalideringen](https://github.com/fredrik-lindseth/Stromkalkulator/blob/v1.17.0/docs/research/revalidering-l3b-september-2026.md). <!--kort-->
- **Har Home Assistant vært nede en stund, hopper akkumulert kostnad opp igjen ved første oppdatering.** Fastleddet regnes nå som den andelen av måneden kalenderen har gått, ikke som en sum av pollene, så timene installasjonen var borte kommer med. Du trenger ikke gjøre noe, men statistikken får et sprang der nedetiden lå. <!--kort-->
- **Månedlig nettleie og Månedlig nettleie total viser nå kostnaden hittil i måneden.** Fastleddet følger den delen av måneden som har forløpt, i stedet for å ta med hele månedsbeløpet fra den 1. Sensorene leser bokførte beløp, og strømstøtten summeres time for time. Beregningen i Forrige måned nettleie er uendret. Se [sensorendringene](https://github.com/fredrik-lindseth/Stromkalkulator/blob/v1.17.0/docs/research/sensorendringer-l3c-september-2026.md). <!--kort-->
- **Oppdaterte nettleiesatser når nå fram til anlegg som allerede er satt opp.** Oppsettet lagret katalogens energiledd på hvert anlegg, og den lagrede verdien vant for alltid, så satsoppdateringene vi har sluppet siden har bare truffet nye installasjoner. Energiledd-feltet i innstillingene er nå et overstyringsfelt, og står det tomt, følger anlegget katalogen. <!--kort-->
- **Enheten på input-sensorene leses nå, i stedet for bare tallet.** En effektsensor i kW ble lest som watt, en energisensor i Wh som kWh og en spotprissensor i NOK/MWh som kroner per kWh. Alle tre gir tall som ser plausible ut og er tusen ganger feil, og ingenting sa fra. Vanlige effekt-, energi- og prisenheter regnes nå om automatisk. Se [input-sensorer.md](docs/input-sensorer.md). <!--kort-->
- **Eksportmåleren i kW ga tusen ganger for lav eksportinntekt.** Feltet krevde watt uten å si det, og uten å sjekke det. Den går nå gjennom samme enhetsomregning som resten, så en plusskunde med kW-sensor får ekte tall i stedet for en inntekt nær null.
- **Energien bokføres på prisen som gjaldt da den ble målt, ikke på prisen som sto på sensoren da vi hentet data.** Før kunne kilowattimer fra én time bli priset med neste times spotpris, avhengig av når pollen falt. En time uten prisprøve blir nå stående uten pris framfor å arve nabotimens.
- **Strømstøtte og Norgespris regnes mot timeprisen, og kilowattimene deles i én del under og én over taket** før prisen legges på. Før ble en time som krysset kWh-taket priset helt på den ene siden av taket.
- **Kapasitetstrinnet regnes av et døgnmaks som holder seg i takt.** Snittet av de tre høyeste døgnene lå under fakturaens verdi, fordi en time som ble ferdig mens måleren var borte aldri ble bokført, og i april var det flaks og ikke margin som ga riktig trinn. I tillegg kunne forrige måneds toppdag arve seg inn i den nye måneden og gi den et trinn den ikke skulle hatt. Se [revalideringen](https://github.com/fredrik-lindseth/Stromkalkulator/blob/v1.17.0/docs/research/revalidering-l3b-september-2026.md).
- **Energibaselinen er bundet til måleren den kom fra.** Byttet du energisensor, ble forskjellen mellom den gamle og den nye telleren tolket som forbruk du aldri hadde hatt, både i månedsforbruket og i timesmaksen. Nå starter en ny kilde en ny baseline med 0 kWh, og månedstallene står urørt.
- **En slettet input-entitet stopper ikke lenger hele oppdateringen.** Forsvant effekt- eller spotprissensoren fra Home Assistant, sto alt stille, også energi og energiledd som ikke trengte den sensoren. Nå meldes den som et utfall, og alt som fortsatt har datagrunnlag regnes videre.
- **En input som ikke leverer blir ikke lenger til 0.** En 0 er en måling som sier at du ikke bruker noe, og det er en annen påstand enn at målingen uteble. Effektsensorens attributt står nå tomt i stedet for å vise 0 kW mens sensoren er borte.
- **Baselinen forkastes ikke lenger etter et døgn uten kontakt.** En hytte som sto avslått i en uke mistet baselinen sin i stillhet, og forbruket i mellomtiden forsvant. Vernet mot et urimelig sprang er fortsatt grensen på 100 kWh, som viser deg tallet i et varsel framfor å kaste det uten å si fra.
- **Et strømbrudd gir ikke lenger varsel om at måleren står stille.** Var Home Assistant av en stund, gikk klokken som måler frossen energisensor videre gjennom nedetiden, og første poll etterpå meldte fra om noe vi aldri hadde sett. Tidspunkter i varslene vises også i lokal tid igjen, ikke UTC.
- **Varselet om input-svikt peker på sensorene som faktisk er nede.** Falt to målere ut samtidig og den ene kom tilbake, sto varselet igjen og pekte på den friske. Nå skrives det om når listen endrer seg, og slettes først når alle er tilbake.
- **Satsvakten ser på kalenderen hvert døgn, ikke bare ved oppstart.** En installasjon som står i månedsvis uten omstart passerte årsskiftet uten at noen så etter, og det er nettopp da forbruksavgiften og nettleien endrer seg. Norgespris-varselet gjelder nå ett anlegg om gangen, og en vanlig lagring i innstillingene låser ikke lenger den gamle satsen på plass.
- **Du får fjernet en valgfri sensor du en gang har valgt.** Tømte du energisensor, eksportmåler eller leverandørprisfeltet i innstillingene, ble bindingen satt inn igjen ved lagring.
- **Reparasjonsvarsler ryddes når du sletter et anlegg.** Varsler knyttet til en config entry ble liggende igjen i Home Assistant etter at entryen var borte.
- **Fjellnett vekter en uke som krysser månedsskiftet med mandagens måned**, slik fellesbestemmelsene deres sier, og vinduet er tolv kalendermåneder målt mot toppens egen dato i stedet for 364 dager. En topp kunne før dø nesten en uke for tidlig.
- **Ti nettselskap har fått nye satser, og seks avrundinger er rettet.** Elinett, Elvenett, Høland og Setskog Elverk, Lysna, Mellom, Nordvest Nett, Norefjell Nett, RK Nett, Sør Aurdal Energi og Telemark Nett endret tariffene sine i juli, august og september, og satsene våre lå igjen på de gamle. Avrundingsrettelsene gjelder tre kapasitetstrinn hos Romsdalsnett og Vestmar Nett, 1 kr/mnd lavere hver, og tre energisatser hos Vestmar Nett og Enida. Tall og kilde per selskap: [satsendringer.md](docs/satsendringer.md).

### Lagt til

- **Vakthold på input-sensorene, med en ny `binary_sensor` som heter Måledata-problem.** HAN-leseren her lå nede 237 timer i strekk uten at noe sa fra. Nå meldes en entitet som har stått utilgjengelig i mer enn 30 minutter, en energiteller som ikke har økt på mer enn terskelen din (default tre timer), en utløpt spotpris-cache og en input-enhet som ikke kan regnes om. Disse varslene forsvinner av seg selv når problemet er borte. Et forkastet energisprang gir et eget reparasjonsvarsel som må kvitteres; kvitteringen gjenoppretter ikke forbruket. <!--kort-->
- **Diagnostikk-dumpen sier hva inputene dine faktisk leverte**, altså tilstand, enhet og alder per rolle, pluss baselinen og hvilke reparasjonsvarsler som står ute. Entitetsnavn og måler-id-er er fortsatt aliasert, og enheten en fremmed sensor oppgir slås opp i vårt eget vokabular før den havner i filen.

### Endret

- **Egendefinert nettselskap bruker nå bare satser du selv legger inn.** Kapasitetstrinnene har fått et eget felt, skrevet som «kW-grense:kr/mnd» rett fra prislisten din. De gamle ti trinnene var en ukildet mal og er fjernet. Se «Hvis dette gjelder oppsettet ditt» nederst dersom du bruker Egendefinert. <!--kort-->
- **øre/kWh godtas nå som spotprisenhet.** Den ble avvist i oppsettet med beskjed om å bygge en malsensor for noe integrasjonen kan gjøre selv.
- **Vaktholdet skiller en slettet entitet fra en som svarer «utilgjengelig»**, og har fått en fjerde deteksjon for en sensor som bytter til en enhet vi ikke kan regne om. Den meldes med en gang, uten 30-minuttersfristen, siden det ikke er noe som går over av seg selv.
- **Lagringsfilens energibaseline har fått nytt format.** Ved første oppstart etter oppdateringen forkastes den gamle avlesningen, fordi de gamle filene verken sier hvilken måler den kom fra eller hvilken enhet den var i. Første nye avlesning setter en ny baseline; forbruk siden siste bokførte avlesning kan dermed gå tapt, også fra eventuell nedetid under oppgraderingen. Allerede lagrede månedsdata, døgnmaksimum og akkumulerte kroner beholdes.
- Roligere brukertekst i oppsett og varsler: versalene er borte, og de lengste setningene er delt.
- Prisside-lenkene for Mellom og Lysna pekte på adresser som er flyttet. Rettet.

### Verifisert

- **ZIP-en på releasesiden kan nå bygges opp igjen og sammenlignes.** Den pakkes fra git-objektene på commiten taggen peker på, så to bygg av samme versjon gir byte-lik fil og samme sha256. Release-noten får en Verifisering-seksjon med commiten og sha256-en, og [SECURITY.md](SECURITY.md) viser hvordan du etterprøver hele kjeden selv.
- **Attestasjonen for v1.16.0 peker på en annen commit enn taggen.** Innholdet i de to commitene er identisk, så filen du lastet ned er koden taggen peker på, men bindingen mellom dem mangler. En attestasjon kan ikke lages i ettertid uten å påstå noe som ikke skjedde, så v1.16.0 blir stående slik. Fra og med denne releasen peker tagg, ZIP og attestasjon på samme commit.
- **Telemark Nett manglet sammenligning i drift-vakten.** fri-nettleie hadde døpt om filen sin til tnett.yml, og unntaket for manglende treff skjulte at sammenligningen ikke ble gjort. Mappingen er rettet. Vakten sier nå fra om det den ikke fikk sjekket, og kjente avvik avgrenses med felt, forventet verdi og utløpsdato.
- **Seksten nettselskapsoppføringer som fikk kapasitetstrinn fra fri-nettleie i juli, er kontrollert mot primærkilden**, med URL og verifiseringsdato per oppføring. Elleve stemte tall for tall, to hadde nye tariffer, og tre hadde avrundingsfeil. Forbehold om tariffdato og metode står i kildekommentarene der prislisten ikke avklarer dem.
- **Arva lar seg verifisere likevel.** Prissiden rendres med JavaScript, men den samme prislisten ligger som ren HTML bak et API-kall siden skriver ut selv. Alle satsene stemte, og selskapet holder nettleien uendret gjennom 2026.
- **BKK-fakturaen for august 2026 er kontrollert mot måledata og publiserte priser.** Coordinatorens kroneregnskap er i tillegg revalidert mot mai, juni og juli, med avvik og toleranser dokumentert i [revalideringen](https://github.com/fredrik-lindseth/Stromkalkulator/blob/v1.17.0/docs/research/revalidering-l3b-september-2026.md).
- **Oppsettsreisen kjøres nå mot ekte Home Assistant**, med kontrollert tid gjennom månedsskifte, sommertidsovergang, målerbytte og strømbrudd, i en egen isolert testlab.

### Dokumentert

- [Incident 007](docs/incidents/007-energiledd-label-inkl-avgifter.md): hvorfor feltet for egendefinert energiledd ba om avgiftene som koden legger på selv, og hvorfor teksten fikk stå i fem versjoner.

### Hvis dette gjelder oppsettet ditt

- **Har du satt egne priser for et nettselskap vi ikke har, sjekk energiledd-satsen din mot prislisten.** Feltet sto merket «inkl. avgifter», mens koden regner satsen som ren nettleie og legger forbruksavgift, Enova og mva på selv. Fulgte du teksten, telles avgiftene to ganger, rundt 10 øre/kWh for høyt i Sør-Norge. Et varsel peker deg dit, og forsvinner når du har rettet eller bekreftet satsen. Se [incident 007](docs/incidents/007-energiledd-label-inkl-avgifter.md).
- **Bruker du Egendefinert nettselskap, fyll inn kapasitetstrinnene fra din egen prisliste.** Til tabellen er lagret under Konfigurer, står sju kapasitetsavhengige sensorer som Ukjent, blant dem månedlig nettleie og estimert månedskostnad. Tallene de viste før kunne se riktige ut, men kom fra en mal uten kilde.
- **Et varsel kan be deg velge om nettleiesatsen skal følge katalogen vår eller være ditt eget tall.** Noen eldre oppsett har en lagret sats vi ikke vet om var et bevisst valg. Vi bruker katalogsatsen mens vi venter på svar; trenger du en egen sats, må du velge overstyring. Varselet blir stående til du har svart.
- **Har du en prissensor uten enhet, får du ett reparasjonsvarsel som ber deg bekrefte at den er i NOK/kWh.** Integrasjonen regner videre som før imens, men antakelsen skal være synlig. Bekrefter du, kommer varselet ikke igjen. Er sensoren egentlig i øre/kWh eller NOK/MWh, sett riktig enhet på selve sensoren, så regner integrasjonen om automatisk.
- **Peker spotprisfeltet ditt mot en sensor i EUR, må du bytte den ut.** Integrasjonen har ingen valutakurs, og den leste tidligere euro som kroner. Nå sier den nei i stedet, og du får et varsel om enheten. Lag en malsensor som regner om til kroner, eller velg en NOK-sensor.
- **Mangler den valgte energisensoren `state_class`, eller er den satt til `measurement`, må du rette oppsettet.** Slike avlesninger avvises også i eksisterende oppsett etter oppdateringen. Velg en kumulativ energiteller med `state_class` `total_increasing` eller `total` under Konfigurer. Er sensoren allerede en kumulativ teller, men mangler metadata, rett metadataene der sensoren er definert. Se [input-sensorer.md](docs/input-sensorer.md).

## [1.16.0]

### Fikset

- **Kostnadssensorene melder nå nullstillingen sin til Home Assistant (`last_reset`)**, så Energy-dashboardet og statistikkgrafene ikke lenger bokfører hele månedssummen som en negativ kostnad i første time av ny måned. Gjelder akkumulert kostnad, dagskostnad og månedssensorene. Hopp som allerede ligger i statistikken må rettes manuelt under Developer tools > Statistics. Rapportert av @kujeger i [#14](https://github.com/fredrik-lindseth/Stromkalkulator/issues/14).
- **Norgesnett hevet nettleien 1. juli 2026**: energiledd dag fra 20,26 til 25,60 øre/kWh og natt fra 13,29 til 13,60 (rene energiledd eks. avgifter), og alle ti kapasitetstrinn, trinn 1 fra 118 til 140 kr/mnd og øverste trinn fra 5067 til 6113. Rapportert av @johannes-tangseth i [#13](https://github.com/fredrik-lindseth/Stromkalkulator/issues/13).

## [1.15.0]

### Endret

- **Strømstøtte aktiv og Norgespris aktiv er nå `binary_sensor`** i stedet for tekstsensorer med «Ja»/«Nei». Automasjoner og kort som peker på de gamle `sensor.*`-entitetene må endres til `binary_sensor.*`.
- **Beløpssensorene bruker «NOK» i stedet for «kr».** Gjelder månedskostnader, differanser og inntekter. «kr» er ikke en gyldig ISO 4217-kode, så frontenden klarte ikke formatere dem som valuta og falt tilbake til rått tall. Verdiene er uendret, bare enheten heter noe annet, og Home Assistant ber deg bekrefte byttet. Kapasitetstrinn beholder `kr/mnd`, siden det er en sats og ikke et pengebeløp.
- Integrasjonen bruker en stabil intern id i stedet for effektsensorens navn, så det å døpe om målersensoren bryter ikke lenger oppsettet. Skjer automatisk.

### Lagt til

- **Støtte for de fire fastledd-modellene som ikke er snitt av de tre høyeste døgnmaksene.** Sør Aurdal Energi bruker månedsmaksen, Fjellnett en lineær sats fra fem sesongvektede ukestopper over løpende tolv måneder, og Alut og Netera fakturerer etter hovedsikringens størrelse. Tinfos publiserer ikke metoden sin og er merket uverifisert. For disse fem var beløpet feil uansett hvor riktige trinnprisene var.
- **Nytt felt «Hovedsikring» for Alut og Netera**, med radene ordrett fra nettselskapets prisliste. Sikringsstørrelse kan ikke leses av en effektsensor. Har du et av selskapene fra før, står kapasitetstrinn-sensoren som Ukjent til du velger raden, og et repair-varsel forteller hvor. Vi gjetter ikke på et trinn.
- **Area Nett er delt i tre oppføringer**, én per prisområde, siden prisen avgjøres av hvilken kommune du bor i. Har du Area Nett fra før, ber et repair-varsel deg velge område.
- Repair-varsel når nettleie- og avgiftssatsene kan være utdaterte, for eksempel ved årsskifte uten oppdatering, og når Norgespris-ordningen kan ha opphørt. Varselet forsvinner av seg selv når satsene er oppdatert.
- Per-DSO `terskel_inkludert` utvidet til Sør Aurdal, som skriver trinnene sine «til og med».

### Fikset

- **Kapasitetstrinn rettet for 44 av 72 nettselskap.** Fjorten av dem hadde en kopiert mal (200/300/450/... kr/mnd) i stedet for priser, resten hadde trinn fra før prisøkningene 1. juli 2026. Avvikene gikk begge veier, opptil 281 kr/mnd for Klive. Kapasitetsleddet er et fast månedsbeløp, så feilen slo rett inn i månedskostnad og fakturaestimat. Se [incident 006](docs/incidents/006-kapasitetstrinn-uten-kilde.md).
- **Alut la på 7,13 øre/kWh forbruksavgift som ikke skal betales.** De leverer til Alta, Loppa og Kvænangen, som alle ligger i tiltakssonen med fritak for både forbruksavgift og mva. Energileddet var 54 % for høyt.
- **Area Nett hadde priser som ikke fantes i noe av de tre prisområdene.** Laveste trinn lå på 250 kr/mnd der riktig er 525, 390 eller 358 avhengig av kommune. Energileddet manglet også sesong, så vintersatsen ble brukt hele året.
- **Elvia hevet nettleien 1. juli 2026 uten at fastleddet fulgte med:** trinn 1 lå på 125 kr/mnd der riktig pris er 150, og øverste trinn på 4570 mot 6800. Dag-energileddet er 28,99 øre (46,40 inkl. alle avgifter). Gjelder også Rakkestad Energi, som er del av Elvia. Rapportert av @Luxomona i [#12](https://github.com/fredrik-lindseth/Stromkalkulator/issues/12).
- **Nettselskapet AS hevet kapasitetsleddet 1. juli 2026** (trinn 1 fra 137,50 til 162,50 kr/mnd). De har heller ikke helgetariff, så helger og helligdager ble regnet som natt i stedet for å følge klokkeslettet. Rapportert av @tbergo i [#11](https://github.com/fredrik-lindseth/Stromkalkulator/issues/11).
- Oppdaterte energiledd for ni nettselskap som hevet prisene 1. juni og 1. juli 2026: Elvia, Glitre, Indre Hordaland, Kystnett, Linja, R-Nett, Rakkestad Energi, Tensio TN og Tensio TS.
- Fjellnett hevet prisene 1. juli 2026: energiledd fra 12,90 til 14,80 øre/kWh og effektsatsen fra 534 til 589 kr/kW/år.
- `loggers` i manifestet pekte på feil namespace, så lognivå satt på integrasjonen traff ikke.

### Verifisert

- **Drift-vakten sjekket bare halve nettleien.** `scripts/sjekk_mot_fri_nettleie.py` sammenlignet energiledd, aldri kapasitetsledd, og var derfor grønn i fire måneder mens 44 nettselskap hadde feil fastledd. Den sammenligner nå fastledd og fastledd-metode i tillegg, alle fem metodene hver på sin akse, og kjøres ukentlig i CI.
- Testene hadde en egen kopi av trinnoppslaget som brukte `<=` der produksjonskoden bruker `<`. Tre påstander beskrev derfor motsatt oppførsel av integrasjonen ved eksakt grensetreff, og var grønne fordi de testet kopien. Oppslaget ligger nå ett sted, brukt av både coordinator og tester.
- Ny regresjonstest: to nettselskap kan ikke ha identiske kapasitetstrinn uten begrunnelse. Ville fanget mal-feilen i april.
- Live-testsensorene i `packages/stromkalkulator_test.yaml` var delvis utdaterte: strømstøtte-testen brukte 2024-terskelen, totalpris-testen antok at alle er spotkunder og feilet for alle med Norgespris, Norgespris-testen sammenlignet to totalpriser som er identiske for en Norgespris-kunde, og åtte entitets-ID-er pekte på sensorer som ikke finnes. Alle tolv tester er grønne nå.
- `prisforskjell_norgespris` viste `din_pris_etter_stotte` og `norgespris_etter_stotte` som samme tall for Norgespris-kunder, så attributtene så ut som 0,50 mot 0,50 med en differanse på 0,51. Nytt attributt `alternativ_etter_stotte` viser ordningen differansen faktisk måles mot.
- Paritetstestene for oversettelser dekket bare sensor- og feilnøkler, aldri config-flow-stegene eller repair-varslene. Et nytt steg uten oversettelse ville vist en rå nøkkel i UI-et.

### Dokumentert

- [Incident 006](docs/incidents/006-kapasitetstrinn-uten-kilde.md): hvorfor 44 nettselskap fikk feil kapasitetstrinn, og hvorfor ingen test fanget det.
- `begrensninger.md` har to nye punkter: nettselskapene med en annen kapasitetsledd-modell, og de tre vi ikke får verifisert godt nok (Area Nett, Arva, Tinfos).

## [1.14.0]

### Endret

- Kapasitetsvarsel er nå en `binary_sensor` (var tekst-sensor med "on"/"off"). Automasjoner som peker på den gamle `sensor.*`-entiteten må oppdateres.
- Strømstøtte-aktiv, Norgespris-aktiv og tariff-sensoren bruker nå enum-device_class med oversatte tilstander. Tilstandsverdiene er uendret, så utility_meter og automasjoner matcher fortsatt.
- Pris-sensorer (NOK/kWh) har ikke lenger `MONETARY` device_class. MONETARY er ment for pengebeløp med valuta, ikke enhetspris. Beløpssensorene (kr/mnd) beholder MONETARY. Kan påvirke visning og langtidsstatistikk for prissensorene.

### Lagt til

- Reconfigure-steg: endre nettselskap, sensorer og innstillinger via standard HA-UI uten å fjerne og legge til integrasjonen på nytt.
- Per-DSO `terskel_inkludert`: nettselskap som legger eksakt kapasitetsgrense i lavere trinn (Alut, Bindal, Føre, Stram) håndteres separat.

### Fikset

- Strømstøtte-terskelen var feil i mva-frie soner (NO4, tiltakssonen). Spotprisen ble målt mot 96,25 øre inkl. mva selv der mva ikke betales, så brukere i nord fikk beregnet for lite støtte. Nå sonebevisst: 77 øre eks. mva der mva ikke gjelder. Se [incident 005](docs/incidents/005-stromstotte-terskel-mva-sone.md).
- Kapasitetstrinn ved eksakt grensetreff (snitt på nøyaktig f.eks. 5,0 kW) havnet i lavere trinn. For BKK og de fleste nettselskap skal det høyere trinnet gjelde. Rettet, verifisert mot fri-nettleies terskeldata.
- Bytte av nettselskap i innstillingene beholdt forrige selskaps energiledd og avgiftssone. Nå avledes de på nytt ved bytte.
- Ved spotpris-bortfall eller kaldstart publiserte prissensorene priser basert på spot lik 0. De viser nå unavailable til en ekte pris finnes, så recorderen ikke fylles med nullpriser.
- Repairs-«Fix»-knappen lastet aldri fordi fix-flowen lå i `__init__.py` i stedet for en `repairs.py`-plattform. Flyttet, med nedgraderingsvern i config-migreringen.
- Config-flow avviste ikke spotsensorer i øre/kWh, som ga 100x feil pris. Avvises nå med tydelig melding.
- Norske brukere fikk engelsk tekst på repair-varsler (`nb.json` manglet issues-seksjonen).
- Leverandørpris ble cachet uten aldersgrense. Nå 2 timer, som spotprisen.
- Negativ effekt fra en feilkonfigurert sensor klippes nå til 0. Fjernet døde og misvisende sensor-attributter.

### Verifisert

- Ny røyktest mot ekte Home Assistant (pytest-homeassistant-custom-component) i egen CI-jobb: verifiserer at oppsett laster og at alle entiteter opprettes.
- mypy er nå blokkerende i CI, kildekoden er typerent. Release kjører kun etter grønn CI, og versjonssjekken feiler ved avvik mellom manifest og pyproject.
- HACS henter nå den kryptografisk attesterte release-zipen, ikke git-tag-arkivet. Attestasjonen dekker filen brukerne faktisk installerer.
- Fjernet rundt 170 tester som testet lokale kopier av logikken i stedet for produksjonskoden, pluss tautologier. Testsuiten er tre ganger raskere med uendret dekning.

### Dokumentert

- README slanket fra 278 til 188 linjer, detaljer flyttet til docs/. Dokumentert egendefinert nettselskap, kapasitetsvarsel-terskel, fakturarapport-knappen, diagnostikk og sesongprising.
- Rettet NO3-avgiftssone-teksten flere steder: mva-fritak er fylkesbasert (Nordland, Troms, Finnmark), ikke prisområde.

### Rensket

- Ryddet i innsjekkede researchfiler og redusert demodata til én måned.

## [1.13.0]

### Lagt til

- Nytt valgfritt config-flow-felt `energy_sensor` (kWh, TOTAL_INCREASING). Hvis konfigurert: integrasjonen bruker delta-akkumulering fra meter-registeret i stedet for Riemann-summering av effektmåleren. Treffer fakturaen ned til 0 Wh, uavhengig av HA-restart-mønster. Se [docs/input-sensorer.md](docs/input-sensorer.md).
- Per-DSO `helligdager_ekstra` i `dso.py`: hvert nettselskap kan definere ekstra datoer som skal regnes som lavtariff. BKK har `["12-24", "12-31"]` (verifisert mot 6 fakturaer). Andre DSO-er starter uten ekstra dager inntil faktura-data sier noe annet.
- Spot-sensor-validering i config_flow og options_flow: avviser sensorer med urimelige enheter (kr, kWh, MWh) eller åpenbart høye verdier (> 2000). Forhindrer at brukere peker spotpris-feltet mot en kr-totalsensor eller en kWh-måler.

### Fikset

- `_last_update` persisteres nå til storage. Tidligere ble feltet nullstilt ved HA-restart slik at akkumulator mistet tid i restart-vinduet. Eget oppsett april 2026: 36 % manglende forbruk i Norgespris-kompensasjon-sensor.
- `_load_stored_data`: `_last_tpi_kwh` restaureres kun hvis `last_update` finnes og er innenfor 24 timer. Forhindrer at en gammel verdi blir baseline ved første poll etter restart.
- `nb.json` og `en.json` manglet label for `spotpris_inkl_mva`. HA viste rå nøkkel-navn i config-flow-UIet.
- Norgespris-kompensasjons-sensor respekterer nå kWh-taket (5000 for bolig, 1000 for fritid). Tidligere akkumulerte den for alle timer, så storforbrukere som krysset taket fikk ~20 % overdrevet besparelse/tap-visning. Selve prisingen var korrekt.
- Tariff-feil rettet for Lnett, Lede og Elvia (2026). Lnett manglet kapasitetstrinn 7-10. Lede hadde feil energiledd og kapasitet ~10 % for høyt. Elvia trinn 6-10 hadde 25-345 kr/mnd avvik. Trippelverifisert mot offisielle prislister.
- Overgang sommertid til vintertid: siste søndag i oktober slo integrasjonen de to fysiske 02-timene (CEST og CET) sammen til én logisk bucket. Kunne forhøye topp-3 for kapasitetstrinn-beregning. Fakturaeffekt null (nettselskapet aggregerer fysisk), men kapasitetsledd-visning er nå korrekt.
- Jul- og nyttårsaften (BKK): 24.12 og 31.12 behandles nå som lavtariff via per-DSO `helligdager_ekstra`. Påvirker dag/natt-split for desember. `HELLIGDAGER_FASTE` i `const.py` inneholder nå bare offisielle norske helligdager etter helligdagsfredsloven.

### Verifisert

- 2126 tester passerer (+125 siden v1.12.1), inkludert hourly-replay mot 6 BKK-fakturaer fra oktober 2025 til april 2026.
- Snapshot-fixtures lagret lokalt for desember 2025 til april 2026 (Nord Pool EUR + NB EUR/NOK). Kan reverifiseres offline.
- Hourly-replay-test mater fixturer time-for-time gjennom `_async_update_data()` og asserter mot fakturatall. Fanger akkumulasjons-bugs som unit-tester ikke ser.
- DSO-tariffer trippelverifisert mot offisielle prislister.

### Dokumentert

- `docs/input-sensorer.md`: opplæring om hver input-sensor, OBIS-koder, Riemann-summering vs delta-akkumulering, anbefalt oppsett per situasjon.
- `docs/begrensninger.md` restrukturert til bruker-fokus.
- `docs/måler-hardware.md` med Kaifa MA304H3E som verifisert rigg, Aidon som referanse for andre brukere.
- `docs/domain-rules.md` og `docs/contributing.md`: per-DSO `helligdager_ekstra` med eksempel og veiledning.
- `docs/research/`: nye filer med audit-trail for klokke-stempling, NOK-omregning, Elhub-data, AMS-måler-spec.
- README, beregninger og sensorer: anbefalt oppsett er med energi-sensor (eksakt mot faktura). Uten den gir 1-5 % avvik. Tidligere ble avviket beskrevet som "normalt" uten å vise løsningen.

### Rensket

- Slettet 433 linjer false-positive-tester (`test_faktura_hourly_snapshot.py`, `test_faktura_validering_nye_felter.py`). Erstattet med ekte ende-til-ende-tester som kjører coordinator-koden.
- Refaktorert `test_property.py`: Hypothesis tester nå ekte coordinator-metoder, ikke test-fil-helpers.

### Migrering

- Bakoverkompatibelt. Brukere uten energi-sensor: ingen endring. Integrasjonen fungerer som før.
- Anbefalt: legg til `energy_sensor` i config via Settings > Devices > Strømkalkulator > Configure. For Pow-U: `sensor.pow_u_ams_tpi`. For Tibber Pulse: `sensor.<navn>_last_meter_consumption`. Se [docs/input-sensorer.md](docs/input-sensorer.md).
- Hvis HA viser 4 reparasjonsmeldinger om `sensor.stromkostnad_per_time_*` etter oppgradering: dette gjelder dine egne template-sensorer (ikke integrasjonen). Klikk gjennom og godkjenn rydding av historiske statistikker.

## [1.12.1]

### Lagt til

- Knapp på "Forrige måned"-enheten som genererer en ferdig fakturaverifiserings-rapport som persistent_notification. Brukeren kopierer rapporten rett inn i et issue, ingen tabeller å fylle ut manuelt. Issue-mal forenklet tilsvarende.

### Fikset

- Migrering av `spotpris_inkl_mva` snudd: setter nå `False` (riktig for HA-core nordpool) for alle eksisterende konfig. Tidligere migrering satt `True` og krevde at brukeren leste repair-issue og slo AV. Det betydde at brukere som ikke leste repair-issue beholdt incident 004-buggen aktiv.
- Repair-issue trigges kun for Sør-Norge der mva-håndteringen utgjør en forskjell, og er nå informativ heller enn påkrevd handling.
- Fjernet URL fra `strings.json` (Hassfest-validering).
- Korrigerte feilaktige `sensor.stromkalkulator_X`-referanser i issue-mal og dokumentasjon. Sensorene heter `sensor.energiledd_dag` osv.
- Absolutte URL-er i issue-maler (relative virket ikke fra issue-konteksten).

## [1.12.0]

### Fikset

- **Spotpris-mva-håndtering** (incident 004): koden antok at spotpris-sensoren leverte priser inkl. mva, men HA-core nordpool-integrasjonen leverer eks. mva. Resultatet var 25 % feil i strømstøtte-trigger, totalpris og Norgespris-besparelse for Sør-Norge-brukere på spotprisavtaler. Nettleie-beregninger var ikke påvirket.
- **Eksportinntekt for plusskunder**: brukte spotpris inkl. mva. Plusskunder får betalt eks. mva av strømleverandøren, så Sør-Norge-eksport ble overrapportert med 25 %. Bruker nå spot_price_eks_mva.
- **Falsk Norgespris-besparelse ved manglende spot-data**: når spotpris-sensor var nede over 2 timer, akkumulerte koden 50 øre/kWh i fiktiv besparelse. Akkumuleringen hopper nå over når spot er ugyldig.
- **Avrundingsavvik mot ekte fakturaer**: DSO-energiledd lagres nå som rene eks-mva-priser. Inkl-mva-verdien beregnes i kode, slik at vi unngår presisjonstap fra display-avrundede summeringer. BKK-faktura: avvik fra 0,004 til 0,001 øre/kWh.

### Lagt til

- Konfigurasjons-felt `spotpris_inkl_mva` (default `False`) som lar brukere med spesielle spotpris-sensorer (egendefinerte template-sensorer, eldre custom_components/nordpool med VAT=true) overstyre normaliseringen.
- Faktura-verifisering som tillit-mekanisme (`docs/fakturaer/verifiser-din-faktura.md`): brukere kan bekrefte at integrasjonen regner riktig for sitt nettselskap. Issue-mal for innsending. README har "Verifisert mot ekte fakturaer"-tabell.
- BKK april 2026-rapport.

### Endret

- DSO-struktur: `energiledd_dag` og `energiledd_natt` er erstattet med `energiledd_dag_eks_mva` og `energiledd_natt_eks_mva`. Verdiene er rene nettleiepriser, eks. forbruksavgift, Enova og MVA.
- Config-versjon bumpet til 3 med automatisk migrering:
  - `v1 → v2`: konverterer lagrede inkl-mva-overrides til eks-mva
  - `v2 → v3`: setter `spotpris_inkl_mva = True` for eksisterende konfig (preserves behavior). Repair-issue oppmuntrer til å sjekke og slå AV om man bruker HA-core nordpool.

### Vedlikehold

- Destillert dokumentasjon: AGENTS, README, CONTRIBUTING, DEVELOPMENT, TESTING, SENSORS, incidents.
- Konsolidert faktura-tester til parametrisert `test_faktura_bkk.py`, valideringer samlet ett sted, test-helpers flyttet til `tests/conftest.py`.
- Mindre kode-rydding: ubrukt `month`-parameter fjernet fra `get_forbruksavgift` og `compute_energiledd_inkl_mva`.
- Ryddet misvisende kommentarer i `dso.py`: kommentarene oppga tidligere sluttprisen (etter avgifter og mva) i stedet for ren energiledd, noe som forvirret reviewere og bidro til incidents 002, 003 og 004.
- Slettet utdaterte planer og fakta-filer.

## [0.55.0]

### Lagt til

- Støtte for flere strømmålere (flere instanser med samme nettselskap, f.eks. to Tibber-pulser i samme nettområde)
- Automatisk migrering ved fusjon av nettselskaper (Skiakernett til Vevig, Norgesnett til Glitre Nett)
- Repair issue varsler bruker etter automatisk migrering, forbruksdata bevares

### Fikset

- Lagring bruker unik nøkkel per instans (`entry_id`) i stedet for nettselskap-ID, slik at data ikke deles mellom instanser
- Eksisterende data migreres automatisk fra gammelt lagringsformat ved oppgradering

### Fjernet

- Norgesnett (fusjonert inn i Glitre Nett)

## [0.31.0] - 2026-01-30

- Sensorer for forrige måned (totalpris, strømstøtte, nettleie)
- Full type annotations
- HACS/brands forberedelser for offisiell HACS-publisering
- Norgespris aktiv-sensor for bedre statusrapportering
- Norske skjermbilder

## [0.23.0] - 2025-12-15

- `totalpris_inkl_avgifter` for total pris inkl. avgifter
- Månedlig forbrukssporing
- Anonymiserte fakturaer for testing
- Brand images og logo

## [0.22.0] - 2025-11-20

- Pytest-migrering for bedre test-dekning
- Type hints

## [0.21.0] - 2025-10-15

- CI badges, HACS-validering, code coverage
- Faktura-tester
- Mypy

## [0.20.0] - 2025-09-10

- ÆØÅ-håndtering i dokumentasjon
- Faktura-verifisering prosess

## [0.19.0] - 2025-08-20

- Strømstøtte 2026 beregninger
- Norgespris-støtte

## [0.17.0] - 2025-07-01

- TariffSensor for dag/natt-tariff
- utility_meter-integrasjon

## [0.16.0] - 2025-06-15

- Avgiftssoner (Standard, Nord-Norge, Tiltakssonen)
- 2026-satser for forbruksavgift

## [0.15.0] - 2025-05-20

- Fire nye nettselskaper: Lede, Lnett, Norgesnett, Arva

## [0.14.0] - 2025-04-10

- Barents Nett og Nordvest Nett
- GitHub Actions release workflow

## [0.13.0] - 2025-03-15

- Test-pakke med unit-tester
- Pre-commit hooks
- Ruff linting

[0.31.0]: https://github.com/fredrik-lindseth/Stromkalkulator/compare/v0.23.0...v0.31.0
[0.23.0]: https://github.com/fredrik-lindseth/Stromkalkulator/compare/v0.22.0...v0.23.0
[0.22.0]: https://github.com/fredrik-lindseth/Stromkalkulator/compare/v0.21.0...v0.22.0
[0.21.0]: https://github.com/fredrik-lindseth/Stromkalkulator/compare/v0.20.0...v0.21.0
[0.20.0]: https://github.com/fredrik-lindseth/Stromkalkulator/compare/v0.19.0...v0.20.0
[0.19.0]: https://github.com/fredrik-lindseth/Stromkalkulator/compare/v0.17.0...v0.19.0
[0.17.0]: https://github.com/fredrik-lindseth/Stromkalkulator/compare/v0.16.0...v0.17.0
[0.16.0]: https://github.com/fredrik-lindseth/Stromkalkulator/compare/v0.15.0...v0.16.0
[0.15.0]: https://github.com/fredrik-lindseth/Stromkalkulator/compare/v0.14.0...v0.15.0
[0.14.0]: https://github.com/fredrik-lindseth/Stromkalkulator/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/fredrik-lindseth/Stromkalkulator/releases/tag/v0.13.0
