_Generert av_ `scripts/research/verify_norgespris_eksakt.py --emit-markdown` (krever de private prisarkivene, se `just snapshot-kurs`).

| Måned | Faktura (kr) | HAN x HA-recorder | Avvik | HAN x Final | Avvik | Elhub x Final | Avvik |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| mai_2026 | -1032.56 | -1033.11 | -0.55 | -1032.91 | -0.35 | -1032.56 | -0.001 |
| juni_2026 | -363.54 | -363.39 | +0.15 | -363.54 | +0.00 | -363.53 | +0.005 |
| juli_2026 | -807.50 | (delvis) |  | (delvis) |  | -807.50 | +0.003 |
| august_2026 | -986.38 | (delvis) |  | (delvis) |  | -986.38 | +0.000 |
| september_2026 | -1140.51 | (delvis) |  | (delvis) |  | -1140.51 | -0.004 |
| oktober_2026 | -1422.10 | (delvis) |  | (delvis) |  | -1422.10 | -0.002 |
| november_2026 | -3371.15 | -3367.94 | +3.21 | -3370.55 | +0.60 | -3371.14 | +0.005 |

HAN-fixturen mangler timer i: juli_2026 (62 timer); august_2026 (177 timer); september_2026 (1 timer); oktober_2026 (1 timer). Måneder med full Elhub-CSV står likevel i tabellen; HAN-kolonnene deres er merket (delvis) og Elhub-kolonnen dekker hele måneden.

Prisårgang-dager (HA-recorderen har foreløpig kurs, publisert er Final):

| Dag | Ukedag | HA/publisert | Timer |
| --- | --- | ---: | ---: |
| 2026-05-02 | lør | 0.99892 | 24 |
| 2026-05-03 | søn | 1.00055 | 24 |
| 2026-05-10 | søn | 1.00444 | 24 |
| 2026-05-17 | søn | 1.00164 | 24 |
| 2026-05-24 | søn | 0.99696 | 21 |
| 2026-05-25 | man | 0.99673 (varierende) | 23 |
| 2026-05-31 | søn | 0.99769 | 24 |
| 2026-06-14 | søn | 0.99558 | 24 |
| 2026-06-21 | søn | 1.00304 | 24 |
| 2026-07-05 | søn | 1.00174 | 24 |
| 2026-07-12 | søn | 1.00243 | 24 |
| 2026-07-19 | søn | 1.00274 | 24 |
| 2026-07-26 | søn | 0.99394 | 20 |
| 2026-08-16 | søn | 1.00281 | 24 |
| 2026-09-06 | søn | 1.00242 | 24 |
| 2026-09-07 | man | 1.00242 | 24 |
| 2026-09-13 | søn | 1.00059 | 24 |
| 2026-09-14 | man | 1.00059 | 24 |
| 2026-09-15 | tir | 0.99974 | 24 |
| 2026-09-16 | ons | 0.99930 | 24 |
| 2026-09-17 | tor | 1.00061 | 24 |
| 2026-09-20 | søn | 0.99865 | 20 |
| 2026-09-23 | ons | 1.00098 | 24 |
| 2026-09-24 | tor | 0.99969 | 24 |
| 2026-09-25 | fre | 0.99769 | 24 |
| 2026-09-26 | lør | 1.00044 | 24 |
| 2026-09-27 | søn | 1.00090 | 24 |
| 2026-09-28 | man | 1.00088 | 20 |
| 2026-10-01 | tor | 1.00060 | 24 |
| 2026-10-04 | søn | 1.00158 | 24 |
| 2026-10-05 | man | 1.00158 | 24 |
| 2026-10-11 | søn | 1.00672 | 24 |
| 2026-10-18 | søn | 1.00527 | 24 |
| 2026-10-19 | man | 1.00527 | 24 |
| 2026-10-25 | søn | 0.99783 (varierende) | 24 |
| 2026-10-26 | man | 0.99830 | 24 |
| 2026-10-31 | lør | 0.99855 | 24 |
| 2026-11-01 | søn | 0.99459 | 24 |
| 2026-11-02 | man | 0.99459 | 24 |
| 2026-11-03 | tir | 0.99978 | 24 |
| 2026-11-04 | ons | 1.00229 | 24 |
| 2026-11-07 | lør | 0.99698 (varierende) | 22 |
| 2026-11-08 | søn | 0.99877 | 24 |
| 2026-11-09 | man | 0.99886 (varierende) | 24 |
| 2026-11-14 | lør | 1.00027 | 24 |
| 2026-11-15 | søn | 1.00044 | 24 |
| 2026-11-16 | man | 1.00044 | 24 |
| 2026-11-19 | tor | 1.00008 | 24 |
| 2026-11-22 | søn | 0.99662 | 24 |
| 2026-11-23 | man | 0.99662 | 24 |
| 2026-11-26 | tor | 0.99885 | 24 |
| 2026-11-29 | søn | 1.00011 | 24 |
| 2026-11-30 | man | 1.00011 | 24 |

Symmetri: mai_2026 har 35 timer med spot under 50 øre inkl. mva (å klippe dem ville flyttet summen -20.61 kr); juni_2026 har 83 timer med spot under 50 øre inkl. mva (å klippe dem ville flyttet summen -27.61 kr); november_2026 har 0 timer med spot under 50 øre inkl. mva (å klippe dem ville flyttet summen +0.00 kr). BKK fakturerer symmetrisk.
