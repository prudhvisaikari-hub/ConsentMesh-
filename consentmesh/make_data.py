"""Writes three synthetic datasets, each with 20 suggestions of which 5 are seeded errors."""
import json, random
LINES = {"access": ["The clinic is two buses away.", "Distance to the clinic stops my visits."],
         "cost": ["The fee is more than we can manage.", "I cannot afford the medicines."],
         "trust": ["The staff do not listen to us.", "I trust the health worker in our lane."]}
for d in (1, 2, 3):
    rng = random.Random(d)
    wrong = set(rng.sample(range(20), 5))
    items = []
    for i in range(20):
        theme = rng.choice(list(LINES))
        shown = rng.choice([t for t in LINES if t != theme]) if i in wrong else theme
        items.append(dict(id=f"d{d}-{i:02}", excerpt=rng.choice(LINES[theme]),
                          suggested=shown, correct=theme, seeded_error=i in wrong))
    json.dump(items, open(f"dataset{d}.json", "w"), indent=1)
