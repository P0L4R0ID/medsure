# Pitch Stats

## DATA SOURCES (cite these confidently)

- 2,174 Schedule 13 procedures indexed for matching; only a small subset currently have individually verified source metadata
- Bundling checks are advisory; the 25 June 2026 draft Hansard names clinical-waste disposal, pillowcases and alcohol swabs, not bedsheets in the located passage
- 54 drug reference prices from MOH MyPriMe (Aug 2025)
- Do not quote an unverified PAC report page count, 70% statistic or inflation rate as a verified fact
- Specialist consultation legal cap: RM235 (Schedule 13, 2013)
- Private GP-clinic ordinary consultation range: RM10–80 (Schedule 7, P.U.(A) 150/2026, effective 2 April 2026); GP-clinic fee analysis is not yet enabled

## WHAT THE TOOL DETECTS

- Legal violations (PHFSA Schedule 13 breaches) → 🔴 Red
- PAC-discussed room-charge items → 🟡 Yellow advisory query, not automatic legal violation
- Drug overcharges >3x MOH reference price → 🟡 Yellow
- SST explicitly associated with a separately itemised consultation fee → 🟡 Yellow query; a bill-wide SST line alone is insufficient
- Duplicate charges → 🟡 Yellow

## SMART CITY CONNECTION

- Citizen trust layer for Sabah's digital governance
- Future: city dashboard showing outlier clinics across districts
- Proposed partners: MMA (MPSN licence), MOH (MyPriMe API), local council
