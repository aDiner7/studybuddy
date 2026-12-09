"""The reviewer's invented term (2026-11-22): what its four classes hold, as data. Every word here is made up for
StudyBuddy Demo University; nothing comes from a real course. demo.seed_reviewer lays it out from the campus day.

Days are offsets from the seed day, except a note's `day`, which is an offset from the last Tuesday before it
(the lecture a student says they missed)."""
from __future__ import annotations

# A syllabus reading per class, as studybuddy.extract.syllabus.SyllabusExtract takes it (term dates are added by the seed).
READINGS = {
    "BIO-101": {"course_name": "Intro to Biology", "grading_scheme": "weighted",
                "components": [{"name": "Lab reports", "weight_pct": 25, "drop_lowest": 1},
                               {"name": "Quizzes", "weight_pct": 15, "drop_lowest": 1},
                               {"name": "Midterm exam", "weight_pct": 25}, {"name": "Final exam", "weight_pct": 35}],
                "attendance_policy": "Attendance is expected at every lab; two missed labs may be made up.",
                "late_policy": "Lab reports lose 10% per day late, up to three days."},
    "ECO-101": {"course_name": "Microeconomics", "grading_scheme": "weighted",
                "components": [{"name": "Problem sets", "weight_pct": 20, "drop_lowest": 1},
                               {"name": "Midterm exam", "weight_pct": 30}, {"name": "Final exam", "weight_pct": 40},
                               {"name": "Participation", "weight_pct": 10}],
                "late_policy": "Problem sets are not accepted late; the lowest one is dropped."},
    "WRI-101": {"course_name": "Writing 101", "grading_scheme": "weighted",
                "components": [{"name": "Persuasive essay", "weight_pct": 30}, {"name": "Research essay", "weight_pct": 35},
                               {"name": "Reading responses", "weight_pct": 20}, {"name": "Workshop participation",
                                                                                 "weight_pct": 15}],
                "late_policy": "Essays lose one third of a letter grade per day late."},
    "HIS-101": {"course_name": "US History", "grading_scheme": "weighted",
                "components": [{"name": "Reading responses", "weight_pct": 20, "drop_lowest": 2},
                               {"name": "Primary source analyses", "weight_pct": 30},
                               {"name": "Midterm exam", "weight_pct": 20}, {"name": "Final exam", "weight_pct": 30}]},
}
# The exams each reading names, by offset from the seed day.
KEY_DATES = {"ECO-101": [("Midterm exam", "midterm", 6, "Supply and demand, elasticity and price controls")],
             "BIO-101": [("Midterm exam", "midterm", 20, "Cells, enzymes and cellular respiration")]}

# When each class meets, as submit_timetable keeps it.
TIMETABLE = [
    {"course_code": "BIO-101", "days": ["TU", "TH"], "start": "10:00", "end": "11:15", "room": "Hale Hall 120",
     "label": "lecture"},
    {"course_code": "ECO-101", "days": ["MO", "WE"], "start": "13:00", "end": "14:15", "room": "Marsh Building 204",
     "label": "lecture"},
    {"course_code": "WRI-101", "days": ["MO", "WE", "FR"], "start": "09:00", "end": "09:50", "room": "Library 3B",
     "label": "seminar"},
    {"course_code": "HIS-101", "days": ["TU", "TH"], "start": "14:00", "end": "15:15", "room": "Hale Hall 210",
     "label": "lecture"},
]

ESSAY_PROMPT = (
    "<h3>Persuasive essay: draft 1</h3>"
    "<p>Write a persuasive essay of 1,200 to 1,500 words that takes a clear position on this question: "
    "<strong>Should our campus require every first-year student to take a course in personal finance?</strong></p>"
    "<p>Your essay should:</p><ul>"
    "<li>state an arguable thesis in your first paragraph;</li>"
    "<li>support it with at least three pieces of evidence, two of them from credible outside sources, cited in MLA "
    "style;</li>"
    "<li>present the strongest counterargument fairly and answer it;</li>"
    "<li>end with a conclusion that says why the question matters, not a summary.</li></ul>"
    "<p>Bring a printed copy to Friday's peer workshop. Submit the draft here as a .docx or PDF.</p>")

ESSAY_RUBRIC = [
    {"description": "Thesis", "points": 20,
     "long_description": "A specific, arguable claim in the opening paragraph that the whole essay defends.",
     "ratings": [{"description": "Clear and arguable", "points": 20}, {"description": "Present but vague", "points": 12},
                 {"description": "Missing or not arguable", "points": 0}]},
    {"description": "Evidence", "points": 30,
     "long_description": "At least three pieces of relevant evidence, two from credible outside sources, each "
                         "explained and tied back to the thesis.",
     "ratings": [{"description": "Strong and well explained", "points": 30},
                 {"description": "Relevant but thin", "points": 18}, {"description": "Little or none", "points": 0}]},
    {"description": "Counterargument", "points": 25,
     "long_description": "The strongest opposing view, stated fairly, with a convincing response.",
     "ratings": [{"description": "Fair and answered", "points": 25}, {"description": "Named, weak reply", "points": 15},
                 {"description": "Missing", "points": 0}]},
    {"description": "Organization and style", "points": 25,
     "long_description": "Paragraphs with clear topic sentences, smooth transitions, correct MLA citations.",
     "ratings": [{"description": "Polished", "points": 25}, {"description": "Uneven", "points": 15},
                 {"description": "Hard to follow", "points": 5}]},
]

# Canvas assignments: (id, course code, name, days from the seed day, points, submission types, description, rubric).
ASSIGNMENTS = [
    (8101, "HIS-101", "Reading response: the Reconstruction amendments", 1, 10, ["online_text_entry"],
     "<p>In 300 words, explain what the 13th, 14th and 15th Amendments each changed, and name one way the promise of "
     "one of them went unkept by 1877.</p>", None),
    (8102, "BIO-101", "Lab report 4: yeast fermentation", 2, 25, ["online_upload"],
     "<p>Write up the yeast fermentation lab: hypothesis, method, your group's CO<sub>2</sub> data at three sugar "
     "concentrations, a graph, and a discussion linking the results to anaerobic respiration.</p>", None),
    (8103, "ECO-101", "Problem set 5: elasticity", 3, 20, ["online_upload"],
     "<p>Questions 1 to 6 on price elasticity of demand, cross-price elasticity and total revenue. Show your "
     "working.</p>", None),
    (8104, "BIO-101", "Quiz 6: cellular respiration", 4, 10, ["online_quiz"],
     "<p>Ten questions on glycolysis, the Krebs cycle and the electron transport chain. 20 minutes, one attempt.</p>",
     None),
    (8105, "WRI-101", "Persuasive essay: draft 1", 5, 100, ["online_upload"], ESSAY_PROMPT, ESSAY_RUBRIC),
    # Sat in class with no prompt on Canvas, as exams usually are, so nothing is staged to draft for it.
    (8106, "ECO-101", "Midterm exam", 6, 100, ["none"], "", None),
    (8107, "HIS-101", "Primary source analysis 2: a Freedmen's Bureau letter", 9, 30, ["online_upload"],
     "<p>Analyse the assigned letter: who wrote it, for whom, what it asks for and what it shows about life in the "
     "South in 1866. 800 words.</p>", None),
]

_RESPIRATION = """## Takeaway

Cellular respiration is how a cell turns the energy stored in glucose into ATP, the molecule that powers almost
everything it does. It runs in three stages: glycolysis in the cytoplasm, then the Krebs cycle and the electron
transport chain in the mitochondria. Oxygen matters only at the very end, as the last electron acceptor.

## Key terms

- **ATP**: the cell's spendable energy. Example: a muscle contraction spends ATP.
- **Glycolysis**: splitting one glucose into two pyruvate, netting 2 ATP. Example: it runs in every cell, even bacteria.
- **NADH / FADH2**: carriers that hold high-energy electrons. Example: the Krebs cycle loads them up.
- **Electron transport chain (ETC)**: proteins in the inner mitochondrial membrane that pass electrons along and pump
  protons. Example: cyanide stops it, which is why it is lethal.
- **Fermentation**: regenerating NAD+ without oxygen. Example: yeast make ethanol and CO2; your muscles make lactate.

## Core ideas

### What does glycolysis produce, and why does it need NAD+?

Glucose (6 carbons) is split into two pyruvate (3 carbons each). The cell invests 2 ATP and makes 4, a net gain of
2 ATP, plus 2 NADH. Like a shop that must spend money on stock before it can sell, the cell spends ATP first.
Glycolysis stops if NAD+ runs out, which is why fermentation exists. Common mistake: saying glycolysis needs oxygen.
It does not.

### What happens in the Krebs cycle?

Each pyruvate becomes acetyl-CoA (releasing one CO2), which enters the cycle. Per glucose, the cycle turns twice and
yields 2 ATP, 6 NADH, 2 FADH2 and 4 more CO2. The CO2 you breathe out comes from here. Common mistake: thinking the
cycle makes most of the ATP. Its real job is loading electron carriers.

### How does the electron transport chain make most of the ATP?

NADH and FADH2 hand electrons to the chain. As electrons move, proteins pump H+ into the intermembrane space, building
a gradient. H+ flows back through ATP synthase, like water through a turbine, making about 26 to 28 ATP. Oxygen takes
the spent electrons and forms water. Common mistake: thinking oxygen makes ATP. It only clears the end of the line.

### What happens without oxygen?

The chain backs up, NADH cannot be emptied, and glycolysis would stop. Fermentation turns pyruvate into lactate (in
muscle) or ethanol and CO2 (in yeast), freeing NAD+ so glycolysis can keep making its 2 ATP.

## How it connects

This builds on enzymes (last Thursday): each step is enzyme-catalysed. Next week's photosynthesis is close to its
mirror image: light energy builds glucose that respiration later breaks down. Lab report 4 tests fermentation.

## About this note

Written from Tuesday's lecture slides and the lecture recording."""

_ENZYMES = """## Takeaway

Enzymes are proteins that speed up reactions by lowering their activation energy, without being used up. Their shape
decides what they act on, so anything that changes the shape (heat, pH, an inhibitor) changes how well they work.

## Key terms

- **Active site**: the pocket where the substrate binds. Example: lactase binds lactose there.
- **Activation energy**: the push a reaction needs to start. Example: a match needs striking before it burns.
- **Denaturation**: losing shape, and so function. Example: an egg white turning solid when cooked.
- **Competitive inhibitor**: a look-alike that blocks the active site.

## Core ideas

### Why does an enzyme speed a reaction up?

It holds the substrate in a position where bonds break or form more easily, so less energy is needed to start.

### Why does temperature help, then hurt?

Warmer molecules collide more often, so the rate rises, until the enzyme's shape starts to break and the rate
collapses. Human enzymes peak near 37 C. Common mistake: saying the enzyme is killed. It is denatured.

### How do inhibitors differ?

A competitive inhibitor competes for the active site, so more substrate overcomes it. A non-competitive one binds
elsewhere and changes the shape, so more substrate does not help.

## How it connects

Every step of cellular respiration (Tuesday) is run by an enzyme."""

_SUPPLY_DEMAND = """## Takeaway

A market price settles where the quantity buyers want equals the quantity sellers offer. Shifts in demand or supply
move that equilibrium in predictable directions, and telling a shift of a curve from a move along it is the whole
skill.

## Key terms

- **Law of demand**: as price rises, quantity demanded falls. Example: fewer lattes bought at $7 than at $4.
- **Equilibrium**: the price where quantity demanded equals quantity supplied.
- **Shift vs movement**: a change in price moves along a curve; anything else (income, tastes, input costs) shifts it.
- **Substitute / complement**: goods used instead of, or together with, each other. Example: tea and coffee; printers
  and ink.

## Core ideas

### What sets the equilibrium price?

Above it, sellers offer more than buyers want (a surplus) and prices fall; below it, a shortage pushes prices up.

### Worked example

Demand Qd = 100 - 2P, supply Qs = 20 + 2P. Setting 100 - 2P = 20 + 2P gives P = 20 and Q = 60.

### What happens when demand rises?

Higher income for a normal good shifts demand right: price and quantity both rise. Common mistake: drawing supply
shifting too, because "sellers sell more". They move along their curve.

### What happens when supply falls?

A frost that destroys oranges shifts supply left: price rises, quantity falls.

## How it connects

Elasticity (next week) measures how far quantity moves when price does."""

_ELASTICITY = """## Takeaway

Price elasticity of demand measures how strongly quantity demanded responds to a price change, in percentages. It
decides whether raising a price brings in more revenue or less, which is why firms and governments care about it.

## Key terms

- **Price elasticity of demand (PED)**: % change in quantity demanded / % change in price, as a positive number.
- **Elastic (PED > 1)**: buyers respond strongly. Example: one brand of cereal.
- **Inelastic (PED < 1)**: buyers barely respond. Example: insulin, petrol in the short run.
- **Cross-price elasticity**: % change in quantity of good A / % change in price of good B; positive for
  substitutes, negative for complements.
- **Income elasticity**: positive for normal goods, negative for inferior goods.

## Core ideas

### How do you compute it with the midpoint method?

PED = (change in Q / average Q) / (change in P / average P). Worked example: price rises from $4 to $6 and quantity
falls from 120 to 80. %dQ = 40/100 = 40%, %dP = 2/5 = 40%, so PED = 1.0 (unit elastic).

### What makes demand more elastic?

Close substitutes, a large share of the budget, a narrow market definition and more time to adjust.

### How does elasticity decide total revenue?

If demand is elastic, a price rise cuts revenue (quantity falls by a bigger percentage). If inelastic, a price rise
raises revenue. Common mistake: assuming a higher price always means more revenue.

### Why is slope not elasticity?

Along a straight-line demand curve the slope is constant but elasticity changes: demand is elastic at high prices
and inelastic at low ones.

## How it connects

Builds on supply and demand; next, price controls and taxes, where elasticity decides who bears the burden."""

_PRICE_CONTROLS = """## Takeaway

A price ceiling below equilibrium causes a shortage; a price floor above equilibrium causes a surplus. Both create
deadweight loss, and the more elastic the curves, the larger the loss.

## Key terms

- **Price ceiling**: a legal maximum price. Example: rent control.
- **Price floor**: a legal minimum price. Example: a minimum wage.
- **Binding**: a ceiling below, or a floor above, equilibrium. A non-binding control changes nothing.
- **Deadweight loss**: trades that would have benefited both sides but no longer happen.

## Core ideas

### Why does a binding ceiling cause a shortage?

At the capped price more people want to buy and fewer want to sell. Worked example with Qd = 100 - 2P and
Qs = 20 + 2P: a ceiling at P = 15 gives Qd = 70 and Qs = 50, a shortage of 20.

### Why does a binding floor cause a surplus?

At the higher price, sellers offer more than buyers take. With the same curves, a floor at P = 25 gives Qs = 70 and
Qd = 50, a surplus of 20.

### Who gains and who loses?

Under a ceiling, buyers who still get the good gain; sellers and the buyers shut out lose. Common mistake: saying
a ceiling always helps buyers as a group.

### How does a tax compare?

A tax drives a wedge between what buyers pay and sellers get. The side with less elastic demand or supply bears more
of it.

## How it connects

Uses equilibrium and elasticity together; the midterm covers all three chapters."""

_ARGUMENT = """## Takeaway

A persuasive essay wins by making one arguable claim, backing it with evidence the reader trusts, and answering the
best objection honestly. The counterargument is not a weakness to hide: handled well, it is where the essay earns
its reader's trust.

## Key terms

- **Thesis**: a specific claim a reasonable person could disagree with. "Social media is bad" is too broad;
  "Colleges should ban phones in first-year lectures" is arguable.
- **Evidence**: facts, data, expert testimony or examples, each explained, not just dropped in.
- **Warrant**: the link that explains why the evidence supports the claim.
- **Counterargument and rebuttal**: the strongest opposing view, stated fairly, then answered.

## Core ideas

### What makes a thesis arguable?

It takes a side, is narrow enough to defend in the length allowed and could be wrong.

### How should evidence be used?

Introduce it, quote or summarise it, then explain what it shows (the "quote sandwich").

### Where does the counterargument go?

Usually after the main points and before the conclusion. Concede what is true, then show why your claim still holds.

### What does a strong conclusion do?

Says why the question matters beyond the essay, instead of repeating the introduction.

## How it connects

Draft 1 of the persuasive essay is due next; Friday's workshop reviews drafts in pairs."""

_RECONSTRUCTION = """## Takeaway

Reconstruction (1865 to 1877) was the attempt to rebuild the Union and define freedom for four million formerly
enslaved people. It produced three constitutional amendments that still shape the law, and it ended with many of its
promises abandoned.

## Key terms

- **13th Amendment (1865)**: abolished slavery, except as punishment for a crime.
- **14th Amendment (1868)**: citizenship for all born in the US, equal protection of the laws.
- **15th Amendment (1870)**: the vote could not be denied on account of race.
- **Freedmen's Bureau**: federal agency that ran schools, courts and aid for freed people.
- **Black Codes**: Southern laws of 1865 to 1866 restricting freed people's labour and movement.
- **Compromise of 1877**: the deal that ended federal troops' presence in the South.

## Core ideas

### Why did Presidential and Congressional Reconstruction clash?

Andrew Johnson wanted quick readmission of Southern states with few conditions; Radical Republicans in Congress
wanted protection for freed people, and passed the Reconstruction Acts over his veto, leading to his impeachment.

### What did freedom mean in practice?

Freed people founded churches and schools, sought land and voted; Black men served in state legislatures and
Congress. Sharecropping, though, left many in debt to landowners.

### Why did Reconstruction end?

Violence by the Ku Klux Klan and others, Northern fatigue, an economic depression in 1873 and the disputed election
of 1876, settled by withdrawing federal troops.

## How it connects

Builds on the Civil War unit; the 14th Amendment returns in the civil rights unit later in the term."""

_Q = lambda q, a: {"question": q, "answer": a}       # noqa: E731

# Finished notes: (course code, chapter, days from the missed Tuesday, from a lecture, markdown, quiz).
NOTES = [
    ("BIO-101", "Enzymes and metabolism", -5, True, _ENZYMES, [
        _Q("Why does adding more substrate overcome a competitive inhibitor but not a non-competitive one?",
           "A competitive inhibitor competes for the active site, so more substrate outcompetes it; a non-competitive "
           "one changes the enzyme's shape elsewhere, so more substrate cannot restore it."),
        _Q("Why does an enzyme's rate fall sharply above about 37 C in humans?",
           "Heat breaks the bonds holding its shape, so the active site no longer fits the substrate (denaturation)."),
        _Q("What does an enzyme change about a reaction, and what does it not change?",
           "It lowers the activation energy, so the reaction is faster; it does not change the reaction's overall "
           "energy change and is not used up."),
        _Q("Give one everyday example of denaturation.", "Cooking an egg: the clear proteins turn solid and white."),
        _Q("How do enzymes connect to cellular respiration?",
           "Every step of glycolysis, the Krebs cycle and the electron transport chain is catalysed by an enzyme.")]),
    ("BIO-101", "Cellular respiration", 0, True, _RESPIRATION, [
        _Q("Where does glycolysis happen, and what is its net yield per glucose?",
           "In the cytoplasm; net 2 ATP and 2 NADH, with 2 pyruvate."),
        _Q("Which stage produces most of a cell's ATP, and roughly how much?",
           "The electron transport chain with ATP synthase, about 26 to 28 ATP per glucose."),
        _Q("What is oxygen's job in cellular respiration?",
           "It is the final electron acceptor at the end of the electron transport chain, forming water."),
        _Q("Why do muscle cells make lactate during a sprint?",
           "Without enough oxygen, NADH cannot be emptied; turning pyruvate into lactate regenerates NAD+ so "
           "glycolysis can keep making ATP."),
        _Q("Where does the CO2 you breathe out come from?",
           "From pyruvate becoming acetyl-CoA and from the Krebs cycle."),
        _Q("How does cellular respiration relate to photosynthesis?",
           "They are near mirror images: photosynthesis uses light to build glucose, respiration breaks it down to "
           "make ATP.")]),
    ("ECO-101", "Supply and demand", -15, True, _SUPPLY_DEMAND, [
        _Q("With Qd = 100 - 2P and Qs = 20 + 2P, find the equilibrium price and quantity.", "P = 20, Q = 60."),
        _Q("A rise in income increases demand for a normal good. What happens to equilibrium price and quantity?",
           "Both rise: demand shifts right, moving along the supply curve."),
        _Q("Is a fall in the price of coffee a shift of the coffee demand curve?",
           "No. It is a movement along the curve; only non-price factors shift it."),
        _Q("A frost destroys much of the orange crop. What happens in the orange market?",
           "Supply shifts left: price rises and quantity falls."),
        _Q("Tea and coffee are substitutes. If coffee's price rises, what happens to tea demand?",
           "It shifts right: tea demand rises.")]),
    ("ECO-101", "Elasticity", -8, True, _ELASTICITY, [
        _Q("Price rises from $4 to $6 and quantity falls from 120 to 80. Find the price elasticity (midpoint).",
           "%dQ = 40/100 = 40%, %dP = 2/5 = 40%, so PED = 1.0, unit elastic."),
        _Q("Demand for a good is inelastic. Does raising its price raise or lower total revenue?",
           "It raises total revenue: quantity falls by a smaller percentage than price rises."),
        _Q("Name three things that make demand more elastic.",
           "Close substitutes, a large share of the budget, a narrowly defined market, more time to adjust."),
        _Q("Cross-price elasticity between two goods is -0.6. What are they?", "Complements."),
        _Q("Why is elasticity not the same as the slope of the demand curve?",
           "Slope is constant along a straight line but elasticity changes: demand is elastic at high prices and "
           "inelastic at low ones.")]),
    ("ECO-101", "Price controls", -1, True, _PRICE_CONTROLS, [
        _Q("With Qd = 100 - 2P and Qs = 20 + 2P, what does a price ceiling of 15 cause?",
           "A shortage of 20: Qd = 70, Qs = 50."),
        _Q("With the same curves, what does a price floor of 25 cause?", "A surplus of 20: Qs = 70, Qd = 50."),
        _Q("When is a price ceiling non-binding?", "When it is set above the equilibrium price."),
        _Q("What is deadweight loss?", "The value of mutually beneficial trades that no longer happen."),
        _Q("Who bears more of a tax: the side with more or less elastic demand or supply?",
           "The less elastic side.")]),
    ("WRI-101", "Building a persuasive argument", -1, True, _ARGUMENT, [
        _Q("What makes a thesis arguable?", "It takes a side, is narrow enough to defend, and could be wrong."),
        _Q("What is a warrant?", "The link that explains why a piece of evidence supports the claim."),
        _Q("Where does a counterargument usually go, and how is it handled?",
           "After the main points, before the conclusion: state it fairly, concede what is true, then answer it."),
        _Q("What should a conclusion do instead of summarising?", "Say why the question matters beyond the essay."),
        _Q("What is the quote sandwich?", "Introduce the evidence, give it, then explain what it shows.")]),
    ("HIS-101", "Reconstruction, 1865-1877", 0, True, _RECONSTRUCTION, [
        _Q("What did each of the 13th, 14th and 15th Amendments do?",
           "13th abolished slavery; 14th gave birthright citizenship and equal protection; 15th barred denying the "
           "vote on account of race."),
        _Q("Why did Andrew Johnson and Congress clash over Reconstruction?",
           "Johnson wanted quick, lenient readmission; Radical Republicans wanted protections for freed people."),
        _Q("What was the Freedmen's Bureau?", "A federal agency running schools, courts and aid for freed people."),
        _Q("Give two reasons Reconstruction ended.",
           "Violence and intimidation in the South, Northern fatigue, the 1873 depression, and the Compromise of 1877."),
        _Q("What were the Black Codes?",
           "Southern laws of 1865 to 1866 that restricted freed people's labour and movement.")]),
]

# Flashcards due today, tied to the ECO elasticity note.
CARDS = [
    ("A price ceiling set below the equilibrium price causes what?\nA) A surplus\nB) A shortage\n"
     "C) No change in quantity traded\nD) A rise in price",
     "B) A shortage. At the capped price, quantity demanded exceeds quantity supplied."),
    ("What does the price elasticity of demand measure?",
     "How much quantity demanded changes when the price changes, in percentage terms."),
    ("Demand for a good is elastic. A firm raises its price by 10%. What happens to its total revenue?",
     "It falls: quantity demanded drops by more than 10%."),
]
