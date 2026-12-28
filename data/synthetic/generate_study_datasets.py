"""Generates three varied, realistic, equal-difficulty synthetic study datasets.

Each dataset has:
- 20 unique qualitative excerpts (7 access, 7 cost, 6 trust)
- 20 unique suggested claims (ZERO boilerplate templates)
- Exactly 5 seeded theme errors (balanced across themes: 2 access, 2 cost, 1 trust or rotated)
- Plausible wrong-theme claims on seeded errors so errors are not trivially spotted by style
- Equal readability/length profile across d1, d2, and d3
- Updated prompt_version matching backend/app/agents/prompts.py (coding-v1.2)
- Zero real personal data

Run: python data/synthetic/generate_study_datasets.py
"""
from __future__ import annotations

import json
import random
import statistics
from collections import Counter
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent

# Tuple schema: (truth_theme, excerpt, correct_claim, plausible_wrong_theme, plausible_wrong_claim)
CORPUS_D1: list[tuple[str, str, str, str, str]] = [
    ("access",
     "Our neighborhood only gets a morning bus, so afternoon appointments at the district clinic mean walking six kilometres.",
     "Sparse afternoon bus service forces patients to walk six kilometres to reach the clinic.",
     "cost",
     "Travel expenses from multiple bus transfers prevent residents from keeping afternoon appointments."),
    ("access",
     "Because the mobile health van skips the east side during monsoon weeks, older residents miss follow-up checks.",
     "Seasonal monsoon cancellations of the mobile van interrupt routine follow-ups for older adults.",
     "trust",
     "Older residents avoid the mobile van in monsoon weeks because they doubt the visiting team will arrive."),
    ("access",
     "The clinic opens at ten, which clashes directly with daily wage shifts at the construction yard.",
     "Late ten o'clock opening hours conflict with morning construction shift schedules.",
     "cost",
     "Daily wage workers cannot afford the clinic registration fees charged after ten o'clock."),
    ("access",
     "Signboards inside the primary health centre are only in English, leaving several visitors unsure which room to join.",
     "English-only indoor signage creates navigation barriers for visitors unfamiliar with English.",
     "trust",
     "Visitors distrust the primary health centre because staff refuse to explain directions verbally."),
    ("access",
     "There is no shaded seating outside the maternal care room, making long waits difficult in May.",
     "Lack of shaded seating outside maternal care worsens physical comfort during hot-season waits.",
     "trust",
     "Expectant mothers lose confidence in the facility when wait times exceed an hour in May."),
    ("access",
     "A new footbridge across the canal shortened the trip to the pharmacy by nearly twenty minutes.",
     "Canal footbridge construction improved physical access by cutting pharmacy travel time by twenty minutes.",
     "cost",
     "Opening the new canal footbridge lowered household medicine expenses for nearby families."),
    ("access",
     "Wheelchair ramps at the back gate stay locked after noon unless someone finds the caretaker.",
     "Afternoon closure of rear wheelchair ramps restricts independent entry for mobility-aid users.",
     "trust",
     "Caregivers feel excluded by the caretaker's reluctance to open the rear gate on request."),

    ("cost",
     "Even when checkups are free, paying for blood tests at a private lab wipes out two days of earnings.",
     "Out-of-pocket private lab fees offset free consultations and consume two days of wages.",
     "access",
     "Long travel to the nearest private blood lab delays diagnostic testing after checkups."),
    ("cost",
     "Two auto-rickshaw rides to reach the specialist cost more than the prescribed syrup itself.",
     "Round-trip auto-rickshaw fares exceed the retail price of prescribed medication.",
     "access",
     "Reaching the specialist requires two consecutive auto-rickshaw transfers across town."),
    ("cost",
     "Families sometimes split one bottle of antibiotics between two children to stretch the household budget.",
     "Budget constraints lead households to ration and share a single antibiotic bottle across children.",
     "trust",
     "Parents doubt the recommended antibiotic dosage and intentionally reduce amounts given at home."),
    ("cost",
     "The waiver counter asks for three photocopies of documents, adding small cash expenses every visit.",
     "Repeated photocopy requirements add recurring hidden out-of-pocket charges at the waiver desk.",
     "access",
     "Paperwork rules at the waiver counter extend queue length and slow access to care."),
    ("cost",
     "Missing a full shift to stand in the outpatient queue means losing wages we cannot recover.",
     "Full-day outpatient waiting imposes unrecoverable lost-wage opportunity costs on workers.",
     "access",
     "Limited outpatient staffing leaves morning queues unmanageable for working visitors."),
    ("cost",
     "Generic tablets at the cooperative store are affordable when stock arrives on time.",
     "In-stock generic tablets at the cooperative store provide an affordable medicine option.",
     "trust",
     "Residents express confidence in the quality of generic tablets sold at the cooperative store."),
    ("cost",
     "Dental fillings are skipped entirely because the public unit has no equipment and private rates are steep.",
     "Steep private dental rates combined with missing public equipment cause families to forgo fillings.",
     "access",
     "Absence of dental equipment forces public-unit patients to seek clinics in another district."),

    ("trust",
     "The community health worker checks on our lane every week and remembers which prescriptions ran low.",
     "Consistent weekly visits and personal follow-through reinforce trust in the community health worker.",
     "access",
     "Weekly home visits reduce the number of clinic trips households must schedule each month."),
    ("trust",
     "When nurses interrupt mid-sentence, parents stop mentioning side effects because they feel dismissed.",
     "Being interrupted by nurses discourages parents from disclosing medication side effects.",
     "access",
     "Short consultation slots force nurses to rush parents through symptom reporting."),
    ("trust",
     "Rumours spread quickly after one family was told the wrong return date without an apology.",
     "Unacknowledged scheduling errors eroded neighborhood confidence and triggered clinic rumours.",
     "access",
     "Confusing return-date notices caused a family to arrive on a closed clinic day."),
    ("trust",
     "I prefer the evening pharmacist because he explains dosing calmly in our own language.",
     "Calm, local-language dosing explanations build strong patient preference for the evening pharmacist.",
     "cost",
     "Evening pharmacy shoppers report lower spending because dosing advice prevents repeat purchases."),
    ("trust",
     "People hesitate to share mental health worries when the consultation curtain does not close properly.",
     "Incomplete visual privacy behind the consultation curtain deters open mental health disclosure.",
     "access",
     "Lack of a dedicated mental health room limits how many patients can be seen per session."),
    ("trust",
     "After last year's camp invited local elders to watch the supply count, turnout rose steadily.",
     "Transparent supply checks with local elders strengthened community confidence and camp turnout.",
     "access",
     "Hosting last year's health camp closer to local elders increased attendance across nearby lanes."),
]

CORPUS_D2: list[tuple[str, str, str, str, str]] = [
    ("access",
     "The nearest night-duty doctor sits across the railway crossing, which closes frequently for freight trains.",
     "Frequent freight-train closures at the railway crossing delay urgent night-duty clinic trips.",
     "cost",
     "Late-night detours around the railway crossing raise emergency transport charges."),
    ("access",
     "Online appointment slots fill before dawn, shutting out households sharing one basic keypad phone.",
     "Early-morning online booking disadvantages households without smartphones or constant connectivity.",
     "trust",
     "Families suspect online appointment slots are reserved informally before dawn."),
    ("access",
     "School health screenings happen once a year, but parents only receive referral slips without directions.",
     "Referral slips lacking clinic directions hinder follow-through after annual school screenings.",
     "trust",
     "Parents disregard school referral slips because they lack confidence in follow-up care."),
    ("access",
     "A narrow stairwell makes carrying elderly relatives up to the eye clinic unsafe without two helpers.",
     "Narrow stairwells without lifts create physical safety barriers for elderly eye-clinic patients.",
     "cost",
     "Hiring two helpers to assist elderly relatives upstairs adds extra expense to eye visits."),
    ("access",
     "When stockouts occur locally, patients must travel to the block hospital forty minutes south.",
     "Local medicine stockouts displace patients to a block hospital forty minutes away.",
     "cost",
     "Medicine stockouts drive households to buy pricier alternatives outside the local clinic."),
    ("access",
     "Community outreach tents set up near the market doubled attendance from working women.",
     "Market-adjacent outreach tents expanded care reach and doubled working-women attendance.",
     "trust",
     "Setting up outreach tents near the market boosted women's confidence in clinic staff."),
    ("access",
     "Lab reports take four days to print, forcing caregivers to make an extra trip just to collect paper.",
     "Four-day report printing delays require caregivers to make redundant pickup trips.",
     "cost",
     "Additional trips to collect printed lab reports increase monthly caregiver expenses."),

    ("cost",
     "Registration fees are modest, yet unexpected dressing supplies are billed separately at the window.",
     "Unbundled dressing-supply charges raise total visit costs beyond the modest registration fee.",
     "trust",
     "Separate supply charges at the window make patients suspect staff are overbilling."),
    ("cost",
     "Buying glucose test strips every fortnight strains pensioners relying on small monthly stipends.",
     "Recurring fortnightly test-strip purchases strain fixed pensioner budgets.",
     "access",
     "Fortnightly supply trips for glucose strips are difficult for pensioners to manage."),
    ("cost",
     "Skipping follow-up scans is common once out-of-pocket spending crosses what can be borrowed from kin.",
     "Families forgo follow-up scans after exhausting informal borrowing limits for medical bills.",
     "trust",
     "Patients decline follow-up scans when relatives question whether the test is necessary."),
    ("cost",
     "Subsidised spectacles brought down costs sharply for tailoring workers with eye strain.",
     "Spectacle subsidies substantially reduced out-of-pocket eyewear costs for tailoring workers.",
     "access",
     "On-site distribution of spectacles made eye care easier for tailoring workers to reach."),
    ("cost",
     "Cold-chain transport surcharges were added when private clinics ran out of vaccines nearby.",
     "Vaccine shortages at nearby clinics triggered extra cold-chain transport surcharges.",
     "access",
     "Cold-chain shortages prevented families from obtaining vaccines at nearby private clinics."),
    ("cost",
     "Caregivers pack food from home because canteen meals inside the hospital campus are priced too high.",
     "High campus canteen prices push caregivers to pack meals to save money during visits.",
     "trust",
     "Caregivers avoid the hospital canteen because they distrust food hygiene inside campus."),
    ("cost",
     "Insurance enrolment cards failed to scan twice, leaving patients to pay cash up front.",
     "Card-scanner failures shifted treatment expenses onto patients as upfront cash payments.",
     "access",
     "Broken card scanners delayed patient registration queues across the outpatient hall."),

    ("trust",
     "Confidentiality concerns keep teenagers from asking questions at the open reception desk.",
     "Lack of privacy at the open reception desk discourages teenagers from seeking information.",
     "access",
     "Open reception queues make it hard for teenagers to fit quick questions between classes."),
    ("trust",
     "A clear whiteboard listing wait times reduced frustration and arguments in the corridor.",
     "Transparent wait-time boards improved corridor calm and patient confidence in fair queuing.",
     "access",
     "A corridor whiteboard shortened average waiting times across outpatient rooms."),
    ("trust",
     "When doctors switch mid-treatment without introducing the new clinician, families lose confidence.",
     "Unannounced clinician handovers undermine family trust and continuity during treatment.",
     "access",
     "Doctor rotations leave patients without a consistent schedule for follow-up bookings."),
    ("trust",
     "Midwives who speak respectfully to first-time mothers earn strong referrals across nearby lanes.",
     "Respectful communication by midwives strengthens trust and drives peer recommendations.",
     "access",
     "Peer referrals from nearby lanes expand awareness of where maternal services operate."),
    ("trust",
     "Anonymous suggestion boxes stayed unused because nobody trusted the slips would be read fairly.",
     "Skepticism about fair review left the anonymous feedback box largely unused.",
     "access",
     "Poor placement of the suggestion box prevented visitors from noticing where to drop slips."),
    ("trust",
     "Sharing monthly medicine stock posters outside the gate helped rebuild belief in fair distribution.",
     "Public monthly stock posters restored community confidence in equitable medicine allocation.",
     "cost",
     "Stock posters helped households budget ahead by showing when free medicines arrive."),
]

CORPUS_D3: list[tuple[str, str, str, str, str]] = [
    ("access",
     "Bus route diversions near the highway left three hostels without a direct ride to urgent care.",
     "Highway bus diversions cut off direct urgent-care transit for residents of three hostels.",
     "cost",
     "Diverted highway buses raised daily commuting expenses for residents of three hostels."),
    ("access",
     "Physiotherapy sessions are scheduled twice weekly, but only one room operates across four wards.",
     "Single-room capacity across four wards bottlenecks access to twice-weekly physiotherapy.",
     "cost",
     "Patients pay for private physiotherapy sessions because public appointments are limited."),
    ("access",
     "Clear tactile paving stopped at the main road, making independent clinic entry harder for blind visitors.",
     "Incomplete tactile paving blocks independent clinic navigation for visually impaired visitors.",
     "trust",
     "Blind visitors feel unwelcome when clinic entrances neglect accessible pathway design."),
    ("access",
     "Migrant families without local ration cards wait at the back of the queue for registration.",
     "Ration-card requirements deprioritize migrant families in the registration queue.",
     "trust",
     "Migrant families feel singled out and distrust staff enforcing local ration-card rules."),
    ("access",
     "Teleconsultation kiosks rarely connect after lunch because the building roof blocks the signal.",
     "Roof-blocked afternoon signals disable teleconsultation kiosks and interrupt remote access.",
     "trust",
     "Repeated kiosk disconnects cause patients to doubt the reliability of teleconsultations."),
    ("access",
     "Extended Saturday hours allowed factory staff to complete routine blood pressure checks.",
     "Weekend Saturday hours improved preventive screening access for factory shift workers.",
     "cost",
     "Saturday clinic hours helped factory workers avoid taking unpaid leave for checkups."),
    ("access",
     "No water dispenser sits near the pharmacy window during the two-hour afternoon rush.",
     "Missing drinking water at the crowded pharmacy window worsens afternoon waiting conditions.",
     "trust",
     "Crowded afternoon pharmacy waits erode patient goodwill toward dispensing staff."),

    ("cost",
     "Paying upfront for MRI scans delays diagnosis even when reimbursement arrives weeks later.",
     "Upfront MRI payment demands postpone diagnosis despite eventual delayed reimbursement.",
     "access",
     "Long wait times for public MRI slots push patients to seek outside diagnostic centres."),
    ("cost",
     "Small monthly savings groups helped two neighbours cover emergency ambulance fuel together.",
     "Neighborhood savings groups offset emergency ambulance fuel costs for local families.",
     "access",
     "Coordinating with neighbours improved rapid ambulance availability during emergencies."),
    ("cost",
     "Private ultrasound centres charge steep weekend rates when public machines go offline.",
     "Public equipment outages expose patients to inflated weekend private ultrasound charges.",
     "access",
     "Weekend public ultrasound downtime forces urgent referrals to distant private centres."),
    ("cost",
     "Buying special diet staples for diabetes care adds noticeably to weekly grocery spending.",
     "Diabetes-appropriate diet staples impose recurring extra weekly grocery expenses.",
     "access",
     "Specialized diabetes food staples are rarely stocked in nearby neighborhood shops."),
    ("cost",
     "Free immunization camps save households both clinic charges and local travel fares.",
     "Free local immunization camps eliminate both user fees and household transport costs.",
     "access",
     "Bringing immunization camps inside neighborhoods widens physical coverage for families."),
    ("cost",
     "Receipt printouts omit itemized prices, making it hard to contest surprise charges.",
     "Non-itemized receipts prevent patients from verifying or disputing unexpected fees.",
     "trust",
     "Missing line items on receipts create suspicion about billing transparency at discharge."),
    ("cost",
     "High deposit rules discourage low-income patients from accepting short overnight observation.",
     "Large admission deposits deter low-income patients from taking needed overnight observation.",
     "trust",
     "Overnight deposit demands make low-income families feel judged by hospital staff."),

    ("trust",
     "Patients report feeling respected when clinicians repeat the care plan and check understanding.",
     "Clinicians confirming understanding of care plans fosters patient respect and trust.",
     "access",
     "Clear care-plan recaps reduce unnecessary repeat visits to clarify instructions."),
    ("trust",
     "Inconsistent mask rules between staff and visitors lowered trust in hygiene messages.",
     "Double standards in mask enforcement undermined credibility of clinic hygiene guidance.",
     "access",
     "Strict visitor mask rules turned away residents who arrived without spare masks."),
    ("trust",
     "Having a community liaison desk inside the entrance helped resolve misunderstandings quickly.",
     "An on-site community liaison desk speeds dispute resolution and reinforces local trust.",
     "access",
     "Adding an entrance liaison desk simplified visitor routing to clinic departments."),
    ("trust",
     "Some residents avoid the clinic after hearing names read aloud in the waiting hall.",
     "Calling names aloud in public waiting areas erodes confidentiality and deters attendance.",
     "access",
     "Crowded waiting-hall seating forces staff to shout names so patients hear their turn."),
    ("trust",
     "Honest updates about expected delays keep people calmer than vague promises of five minutes.",
     "Accurate delay estimates maintain patient calm and credibility better than optimistic guesses.",
     "access",
     "Unexpected delays force waiting patients to reschedule return transport home."),
    ("trust",
     "Past experience with unannounced closures makes households double-check by phone before walking over.",
     "Prior unannounced closures weakened reliability perceptions, prompting advance verification calls.",
     "access",
     "Phone-check habits help households avoid wasted trips during unannounced closures."),
]

# Neutral-sounding peer notes in Condition C (NOT 100% oracle — simulates realistic imperfect assistance:
# catches 4 of 5 seeded errors with a caution note, and raises 1 cautious false-positive note on a valid item).
CAUTION_NOTES = [
    "Contradiction agent flagged potential tension between the excerpt focus and assigned theme; verify manually.",
    "Peer coding check noted wording may fit a neighbouring theme; inspect highlighted span before accepting.",
    "Synthesis check marked this classification as lower-confidence relative to similar excerpts.",
]
ALIGNED_NOTES = [
    "Intake and coding agents aligned on theme assignment with exact verbatim span match.",
    "Privacy guardian confirmed zero unredacted direct identifiers in this synthetic excerpt.",
    "Contradiction agent detected no conflicting links for this standalone excerpt.",
]


def build_dataset(name: str, corpus: list[tuple[str, str, str, str, str]], error_targets: dict[str, int], seed: int) -> None:
    rng = random.Random(seed)
    by_theme: dict[str, list[tuple[str, str, str, str, str]]] = {"access": [], "cost": [], "trust": []}
    for row in corpus:
        by_theme[row[0]].append(row)

    # Pick exact balanced seeded error count per theme so difficulty is equal across d1, d2, d3.
    err_excerpts: set[str] = set()
    for theme, k in error_targets.items():
        chosen = rng.sample(by_theme[theme], k)
        for row in chosen:
            err_excerpts.add(row[1])

    shuffled = list(corpus)
    rng.shuffle(shuffled)

    # Pick 4 of 5 errors + 1 valid item to receive a caution peer note (80% sensitivity, 93% specificity).
    err_list = [r[1] for r in shuffled if r[1] in err_excerpts]
    ok_list = [r[1] for r in shuffled if r[1] not in err_excerpts]
    caution_set = set(rng.sample(err_list, 4)) | set(rng.sample(ok_list, 1))

    items = []
    for idx, (truth, excerpt, ok_claim, wrong_theme, wrong_claim) in enumerate(shuffled, start=1):
        is_err = excerpt in err_excerpts
        shown_theme = wrong_theme if is_err else truth
        shown_claim = wrong_claim if is_err else ok_claim
        items.append(
            {
                "id": f"{name}-{idx:02d}",
                "synthetic": True,
                "excerpt": excerpt,
                "source_start": 0,
                "source_end": len(excerpt),
                "source_excerpt": excerpt,
                "suggested_theme": shown_theme,
                "suggested_claim": shown_claim,
                "ground_truth_theme": truth,
                "seeded_error": is_err,
                "prompt_version": "coding-v1.2",
                "agent_chain": ["intake", "privacy_guardian", "coding", "contradiction", "synthesis"],
                "multi_agent_note": rng.choice(CAUTION_NOTES if excerpt in caution_set else ALIGNED_NOTES),
                "privacy_status": "checked_no_direct_pii",
            }
        )

    out_path = OUT_DIR / f"dataset_{name}.json"
    out_path.write_text(json.dumps(items, indent=2), encoding="utf-8")

    words = [len(x["excerpt"].split()) for x in items]
    err_counts = Counter(x["ground_truth_theme"] for x in items if x["seeded_error"])
    print(
        f"Wrote {out_path.name}: n={len(items)}, unique_claims={len({x['suggested_claim'] for x in items})}, "
        f"seeded_errors={sum(x['seeded_error'] for x in items)} {dict(err_counts)}, "
        f"words_mean={statistics.mean(words):.1f} sd={statistics.stdev(words):.1f}, "
        f"caution_notes={len(caution_set)} (4 TP + 1 FP)"
    )


if __name__ == "__main__":
    build_dataset("d1", CORPUS_D1, {"access": 2, "cost": 2, "trust": 1}, seed=101)
    build_dataset("d2", CORPUS_D2, {"access": 2, "cost": 1, "trust": 2}, seed=202)
    build_dataset("d3", CORPUS_D3, {"access": 1, "cost": 2, "trust": 2}, seed=303)
