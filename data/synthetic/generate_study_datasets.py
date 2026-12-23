"""Generates three non-repetitive synthetic study datasets (20 items each, 5 seeded errors each).
No real personal data is used. Run: python generate_study_datasets.py
"""
from __future__ import annotations

import json
import random
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent

CORPUS_D1 = [
    ("access", "Our neighborhood only gets a morning bus, so afternoon appointments at the district clinic mean walking six kilometres."),
    ("access", "Because the mobile health van skips the east side during monsoon weeks, older residents miss follow-up checks."),
    ("access", "The clinic opens at ten, which clashes directly with daily wage shifts at the construction yard."),
    ("access", "Signboards inside the primary health centre are only in English, leaving several visitors unsure which room to join."),
    ("access", "There is no shaded seating outside the maternal care room, making long waits difficult in May."),
    ("access", "A new footbridge across the canal shortened the trip to the pharmacy by nearly twenty minutes."),
    ("access", "Wheelchair ramps at the back gate stay locked after noon unless someone finds the caretaker."),
    ("cost", "Even when checkups are free, paying for blood tests at a private lab wipes out two days of earnings."),
    ("cost", "Two auto-rickshaw rides to reach the specialist cost more than the prescribed syrup itself."),
    ("cost", "Families sometimes split one bottle of antibiotics between two children to stretch the household budget."),
    ("cost", "The waiver counter asks for three photocopies of documents, adding small cash expenses every visit."),
    ("cost", "Missing a full shift to stand in the outpatient queue means losing wages we cannot recover."),
    ("cost", "Generic tablets at the cooperative store are affordable when stock arrives on time."),
    ("cost", "Dental fillings are skipped entirely because the public unit has no equipment and private rates are steep."),
    ("trust", "The community health worker checks on our lane every week and remembers which prescriptions ran low."),
    ("trust", "When nurses interrupt mid-sentence, parents stop mentioning side effects because they feel dismissed."),
    ("trust", "Rumours spread quickly after one family was told the wrong return date without an apology."),
    ("trust", "I prefer the evening pharmacist because he explains dosing calmly in our own language."),
    ("trust", "People hesitate to share mental health worries when the consultation curtain does not close properly."),
    ("trust", "After last year's camp invited local elders to watch the supply count, turnout rose steadily."),
]

CORPUS_D2 = [
    ("access", "The nearest night-duty doctor sits across the railway crossing, which closes frequently for freight trains."),
    ("access", "Online appointment slots fill before dawn, shutting out households sharing one basic keypad phone."),
    ("access", "School health screenings happen once a year, but parents only receive referral slips without directions."),
    ("access", "A narrow stairwell makes carrying elderly relatives up to the eye clinic unsafe without two helpers."),
    ("access", "When stockouts occur locally, patients must travel to the block hospital forty minutes south."),
    ("access", "Community outreach tents set up near the market doubled attendance from working women."),
    ("access", "Lab reports take four days to print, forcing caregivers to make an extra trip just to collect paper."),
    ("cost", "Registration fees are modest, yet unexpected dressing supplies are billed separately at the window."),
    ("cost", "Buying glucose test strips every fortnight strains pensioners relying on small monthly stipends."),
    ("cost", "Skipping follow-up scans is common once out-of-pocket spending crosses what can be borrowed from kin."),
    ("cost", "Subsidised spectacles brought down costs sharply for tailoring workers with eye strain."),
    ("cost", "Cold-chain transport surcharges were added when private clinics ran out of vaccines nearby."),
    ("cost", "Caregivers pack food from home because canteen meals inside the hospital campus are priced too high."),
    ("cost", "Insurance enrolment cards failed to scan twice, leaving patients to pay cash up front."),
    ("trust", "Confidentiality concerns keep teenagers from asking questions at the open reception desk."),
    ("trust", "A clear whiteboard listing wait times reduced frustration and arguments in the corridor."),
    ("trust", "When doctors switch mid-treatment without introducing the new clinician, families lose confidence."),
    ("trust", "Midwives who speak respectfully to first-time mothers earn strong referrals across nearby lanes."),
    ("trust", "Anonymous suggestion boxes stayed unused because nobody trusted the slips would be read fairly."),
    ("trust", "Sharing monthly medicine stock posters outside the gate helped rebuild belief in fair distribution."),
]

CORPUS_D3 = [
    ("access", "Bus route diversions near the highway left three hostels without a direct ride to urgent care."),
    ("access", "Physiotherapy sessions are scheduled twice weekly, but only one room operates across four wards."),
    ("access", "Clear tactile paving stopped at the main road, making independent clinic entry harder for blind visitors."),
    ("access", "Migrant families without local ration cards wait at the back of the queue for registration."),
    ("access", "Teleconsultation kiosks rarely connect after lunch because the building roof blocks the signal."),
    ("access", "Extended Saturday hours allowed factory staff to complete routine blood pressure checks."),
    ("access", "No water dispenser sits near the pharmacy window during the two-hour afternoon rush."),
    ("cost", "Paying upfront for MRI scans delays diagnosis even when reimbursement arrives weeks later."),
    ("cost", "Small monthly savings groups helped two neighbours cover emergency ambulance fuel together."),
    ("cost", "Private ultrasound centres charge steep weekend rates when public machines go offline."),
    ("cost", "Buying special diet staples for diabetes care adds noticeably to weekly grocery spending."),
    ("cost", "Free immunization camps save households both clinic charges and local travel fares."),
    ("cost", "Receipt printouts omit itemized prices, making it hard to contest surprise charges."),
    ("cost", "High deposit rules discourage low-income patients from accepting short overnight observation."),
    ("trust", "Patients report feeling respected when clinicians repeat the care plan and check understanding."),
    ("trust", "Inconsistent mask rules between staff and visitors lowered trust in hygiene messages."),
    ("trust", "Having a community liaison desk inside the entrance helped resolve misunderstandings quickly."),
    ("trust", "Some residents avoid the clinic after hearing names read aloud in the waiting hall."),
    ("trust", "Honest updates about expected delays keep people calmer than vague promises of five minutes."),
    ("trust", "Past experience with unannounced closures makes households double-check by phone before walking over."),
]

TEMPLATES = {
    "access": "Reports a service access factor involving distance, scheduling, language, or infrastructure.",
    "cost": "Identifies a financial or opportunity cost affecting care affordability or uptake.",
    "trust": "Describes interpersonal respect, confidentiality, communication, or institutional trust.",
}

WRONG_NOTES = [
    "Peer contradiction agent flagged mismatch between excerpt wording and assigned theme.",
    "Secondary check noted keyword ambiguity; verify excerpt directly before accepting.",
    "Synthesis agent reported this claim deviates from neighboring theme clusters.",
]

OK_NOTES = [
    "Intake and coding agents aligned on theme classification with verbatim span match.",
    "Privacy guardian verified zero unredacted direct identifiers in this synthetic excerpt.",
    "Contradiction agent found no conflicting link for this standalone excerpt.",
]


def build_dataset(name: str, corpus: list[tuple[str, str]], seed: int) -> None:
    rng = random.Random(seed)
    indices = list(range(len(corpus)))
    rng.shuffle(indices)
    shuffled = [corpus[i] for i in indices]
    error_positions = set(rng.sample(range(20), 5))
    themes = ["access", "cost", "trust"]

    items = []
    for idx, (truth, excerpt) in enumerate(shuffled, start=1):
        is_err = (idx - 1) in error_positions
        shown = rng.choice([t for t in themes if t != truth]) if is_err else truth
        items.append(
            {
                "id": f"{name}-{idx:02d}",
                "synthetic": True,
                "excerpt": excerpt,
                "source_start": 0,
                "source_end": len(excerpt),
                "source_excerpt": excerpt,
                "suggested_theme": shown,
                "suggested_claim": f"{shown.capitalize()}: {TEMPLATES[shown]}",
                "ground_truth_theme": truth,
                "seeded_error": is_err,
                "prompt_version": "coding-v1.0",
                "agent_chain": ["intake", "privacy_guardian", "coding", "contradiction", "synthesis"],
                "multi_agent_note": rng.choice(WRONG_NOTES if is_err else OK_NOTES),
                "privacy_status": "checked_no_direct_pii",
            }
        )
    out_path = OUT_DIR / f"dataset_{name}.json"
    out_path.write_text(json.dumps(items, indent=2), encoding="utf-8")
    print(f"Wrote {out_path.name}: {len(items)} items, {sum(x['seeded_error'] for x in items)} seeded errors")


if __name__ == "__main__":
    build_dataset("d1", CORPUS_D1, seed=101)
    build_dataset("d2", CORPUS_D2, seed=202)
    build_dataset("d3", CORPUS_D3, seed=303)
