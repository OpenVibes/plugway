"""Five of the demo's MCP servers: Recipes, Garden, Ledger, Library and Chores. All people and data are invented."""

from __future__ import annotations

import random

from .demo_kit import DANGER, READ, WRITE, has, pick, rows, server

# ==================================================================== Recipes

recipes = server("Recipes", "Your cookbook: search it, plan the week and make the shopping list.\n\n"
                 "Search before you add, many dishes are in there already. Amounts are for the number of people in `serves`.")
COOKBOOK = {
    "Tomato and lentil soup": {"serves": 4, "minutes": 35, "tags": "soup vegan quick", "needs": "red lentils 200 g, tomatoes 800 g, onion 1, cumin 2 tsp"},
    "Mushroom risotto": {"serves": 2, "minutes": 40, "tags": "rice vegetarian", "needs": "risotto rice 180 g, mushrooms 300 g, parmesan 50 g, stock 700 ml"},
    "Lemon chicken traybake": {"serves": 4, "minutes": 55, "tags": "oven chicken", "needs": "chicken thighs 8, potatoes 700 g, lemons 2, thyme 4 sprigs"},
    "Chickpea curry": {"serves": 4, "minutes": 30, "tags": "vegan quick curry", "needs": "chickpeas 800 g, coconut milk 400 ml, spinach 200 g, ginger 20 g"},
    "Buckwheat pancakes": {"serves": 3, "minutes": 25, "tags": "breakfast sweet", "needs": "buckwheat flour 150 g, milk 300 ml, eggs 2, butter 30 g"},
    "Plum cake": {"serves": 8, "minutes": 70, "tags": "baking sweet", "needs": "plums 600 g, flour 250 g, butter 125 g, eggs 3, sugar 120 g"},
}


@recipes.tool(annotations=READ)
def search_recipes(query: str = "", tag: str = "", max_minutes: int = 240) -> str:
    """Search the cookbook by dish, ingredient or tag."""
    return rows(f"{n} ({r['minutes']} min, serves {r['serves']}; {r['tags']})" for n, r in COOKBOOK.items()
                if has(f"{query} {tag}", n, r["tags"], r["needs"]) and r["minutes"] <= max_minutes)


@recipes.tool(annotations=READ)
def get_recipe(name: str) -> str:
    """Read one recipe with its ingredients and time."""
    r = pick(COOKBOOK, name, "recipe")
    return f"{name}, serves {r['serves']}, {r['minutes']} minutes\nIngredients: {r['needs']}"


@recipes.tool(annotations=READ)
def scale_recipe(name: str, people: int) -> str:
    """Work out the ingredients of a recipe for another number of people."""
    r = pick(COOKBOOK, name, "recipe")
    return f"Multiply everything by {people / r['serves']:.2g}: {r['needs']}"


@recipes.tool(annotations=WRITE)
def add_recipe(name: str, ingredients: str, minutes: int, serves: int = 4, tags: str = "") -> str:
    """Add a new recipe to the cookbook."""
    COOKBOOK[name] = {"serves": serves, "minutes": minutes, "tags": tags, "needs": ingredients}
    return f"Added {name}."


@recipes.tool(annotations=WRITE)
def edit_recipe(name: str, ingredients: str = "", minutes: int = 0) -> str:
    """Change the ingredients or the time of a recipe."""
    r = pick(COOKBOOK, name, "recipe")
    r.update({k: v for k, v in (("needs", ingredients), ("minutes", minutes)) if v})
    return f"Changed {name}."


@recipes.tool(annotations=WRITE)
def plan_week(dinners: int = 5, vegetarian: bool = False) -> str:
    """Plan dinners for the coming week from the cookbook."""
    names = [n for n, r in COOKBOOK.items() if not vegetarian or "chicken" not in r["tags"]]
    return rows(f"{day}: {names[i % len(names)]}" for i, day in enumerate(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"][:dinners]))


@recipes.tool(annotations=READ)
def shopping_list(recipes: list[str]) -> str:
    """Make one shopping list of groceries for several recipes."""
    return rows(item for n in recipes for item in pick(COOKBOOK, n, "recipe")["needs"].split(", "))


@recipes.tool(annotations=DANGER)
def delete_recipe(name: str) -> str:
    """Delete a recipe from the cookbook for good."""
    pick(COOKBOOK, name, "recipe")
    del COOKBOOK[next(k for k in COOKBOOK if k.lower() == name.lower())]
    return f"Deleted {name}."


# ==================================================================== Garden: no annotations at all, so names must do

garden = server("Garden", "The beds behind the house: what grows where, what needs water, what was picked.")
BEDS = {"North bed": {"kale": "planted 12 April", "leeks": "planted 2 May"}, "South bed": {"tomatoes": "planted 20 May", "basil": "planted 1 June"},
        "Herb box": {"thyme": "third year", "chives": "second year"}, "Greenhouse": {"cucumbers": "planted 3 May", "peppers": "planted 9 May"}}
WATERED: list[str] = ["Greenhouse, yesterday evening", "South bed, two days ago"]


@garden.tool()
def list_beds() -> str:
    """All beds and what grows in them."""
    return rows(f"{b}: {', '.join(p)}" for b, p in BEDS.items())


@garden.tool()
def get_plant(plant: str) -> str:
    """Where a plant grows and since when."""
    return rows((f"{p} in {b}, {since}" for b, ps in BEDS.items() for p, since in ps.items() if has(plant, p)), f"No {plant} in any bed.")


@garden.tool()
def what_to_water() -> str:
    """Which beds are dry and need watering today."""
    return "- South bed: dry, 6 litres\n- North bed: fine until tomorrow\n- Greenhouse: 4 litres in the evening"


@garden.tool()
def log_watering(bed: str, litres: float = 5) -> str:
    """Note that a bed was watered."""
    pick(BEDS, bed, "bed")
    WATERED.insert(0, f"{bed}, {litres:g} litres, just now")
    return f"Noted {litres:g} litres for {bed}."


@garden.tool()
def add_plant(bed: str, plant: str) -> str:
    """Put a new plant in a bed."""
    pick(BEDS, bed, "bed")[plant] = "planted today"
    return f"{plant} is in {bed}."


@garden.tool()
def harvest_history(year: int = 2026) -> str:
    """What was picked this year, with weights."""
    return f"Harvest {year}\n- 4 June: 1.2 kg strawberries\n- 19 July: 3.4 kg tomatoes\n- 2 August: 0.9 kg beans\n- 14 September: 5.1 kg potatoes"


@garden.tool()
def remove_plant(bed: str, plant: str) -> str:
    """Take a plant out of a bed."""
    if pick(BEDS, bed, "bed").pop(plant, None) is None:
        raise ValueError(f"There is no {plant} in {bed}.")
    return f"Took {plant} out of {bed}."


# ==================================================================== Ledger

ledger = server("Ledger", "Household money: accounts, spending by category and budgets.\n\nAmounts are in euros. Never guess an amount, look it up.")
SHOPS = [("Greengrocer", "groceries", 34), ("Bakery on the corner", "groceries", 9), ("City trains", "transport", 23), ("Cinema Lux", "fun", 21),
         ("Water company", "home", 48), ("Bookshop Quill", "books", 27), ("Pharmacy", "health", 16), ("Hardware store", "home", 39)]
_dice = random.Random(7)
SPENT = [{"id": n, "month": 1 + n % 12, "day": 1 + _dice.randrange(28), "to": to, "category": c, "euros": round(base * _dice.uniform(0.6, 1.7), 2)}
         for n in range(1, 1201) for to, c, base in [_dice.choice(SHOPS)]]
BUDGETS = {"groceries": 420, "transport": 120, "fun": 90, "home": 200, "books": 40, "health": 60}


def _line(t: dict) -> str:
    return f"#{t['id']} 2026-{t['month']:02}-{t['day']:02} {t['to']}: {t['euros']:.2f} ({t['category']})"


@ledger.tool(annotations=READ)
def list_accounts() -> str:
    """The accounts and what is on them."""
    return "- Everyday: 2,318.40\n- Savings: 11,250.00\n- Holiday jar: 640.00"


@ledger.tool(annotations=READ)
def search_transactions(query: str, month: int = 0, limit: int = 20) -> str:
    """Find payments by shop, category or month."""
    return rows([_line(t) for t in SPENT if has(query, t["to"], t["category"]) and month in (0, t["month"])][:limit])


@ledger.tool(annotations=READ)
def get_month(month: int) -> str:
    """What was spent in a month, by category, next to the budget."""
    spent = {c: sum(t["euros"] for t in SPENT if t["month"] == month and t["category"] == c) for c in BUDGETS}
    return rows(f"{c}: {s:.2f} of {BUDGETS[c]}" for c, s in spent.items())


@ledger.tool(annotations=READ)
def compare_months(first: int, second: int) -> str:
    """Compare the spending of two months."""
    a, b = (sum(t["euros"] for t in SPENT if t["month"] == m) for m in (first, second))
    return f"Month {first}: {a:.2f}, month {second}: {b:.2f}, difference {b - a:+.2f}"


@ledger.tool(annotations=READ)
def export_year(year: int = 2026) -> str:
    """Every payment of a year as plain text, one per line. Long."""
    return f"Payments in {year}\n" + "\n".join(_line(t) for t in sorted(SPENT, key=lambda t: (t["month"], t["day"])))


@ledger.tool(annotations=WRITE)
def add_expense(to: str, euros: float, category: str) -> str:
    """Write down a payment."""
    pick(BUDGETS, category, "category")
    SPENT.append({"id": len(SPENT) + 1, "month": 12, "day": 23, "to": to, "category": category, "euros": euros})
    return f"Noted {euros:.2f} to {to}."


@ledger.tool(annotations=WRITE)
def set_budget(category: str, euros: int) -> str:
    """Set the monthly budget of a category."""
    BUDGETS[category] = euros
    return f"{category}: {euros} a month."


@ledger.tool(annotations=DANGER)
def delete_transaction(id: int) -> str:
    """Delete a payment from the books."""
    found = next((t for t in SPENT if t["id"] == id), None)
    if not found:
        raise ValueError(f"There is no payment #{id}.")
    SPENT.remove(found)
    return f"Deleted {_line(found)}."


# ==================================================================== Library

library = server("Library", "The books at home: who has which, what was read and how it was.")
BOOKS = {"The Salt Road": ["Ines Varga", 4, ""], "A Field Guide to Quiet": ["Tom Aldous", 5, "Priya"], "Clockmaker's Winter": ["Mara Lind", 3, ""],
         "Bread and Weather": ["Jonas Rehm", 4, "Theo"], "The Ninth Lighthouse": ["Ines Varga", 0, ""], "Small Engines": ["K. Okafor", 5, ""]}


@library.tool(annotations=READ)
def search_books(query: str) -> str:
    """Search the shelves by title or author."""
    return rows(f"{t} by {a}" + (f" (lent to {who})" if who else "") for t, (a, _, who) in BOOKS.items() if has(query, t, a))


@library.tool(annotations=READ)
def get_book(title: str) -> str:
    """One book: author, rating and who has it."""
    a, stars, who = pick(BOOKS, title, "book")
    return f"{title} by {a}, {f'{stars} of 5 stars' if stars else 'not read yet'}, {f'lent to {who}' if who else 'on the shelf'}"


@library.tool(annotations=READ)
def list_loans() -> str:
    """Books that are lent out, and to whom."""
    return rows(f"{t}: {who}" for t, (_, _, who) in BOOKS.items() if who)


@library.tool(annotations=WRITE)
def lend_book(title: str, to: str) -> str:
    """Note that somebody borrows a book."""
    pick(BOOKS, title, "book")[2] = to
    return f"{to} has {title} now."


@library.tool(annotations=WRITE)
def return_book(title: str) -> str:
    """Note that a book came back."""
    pick(BOOKS, title, "book")[2] = ""
    return f"{title} is back on the shelf."


@library.tool(annotations=WRITE)
def add_book(title: str, author: str) -> str:
    """Put a new book on the shelves."""
    BOOKS[title] = [author, 0, ""]
    return f"Added {title}."


@library.tool(annotations=WRITE)
def rate_book(title: str, stars: int) -> str:
    """Give a book one to five stars."""
    pick(BOOKS, title, "book")[1] = stars
    return f"{title}: {stars} stars."


@library.tool(annotations=READ)
def reading_stats() -> str:
    """How many books were read, by month and author."""
    return "14 books in 2026, most in July (4). Favourite author: Ines Varga."


# ==================================================================== Chores

chores = server("Chores", "Who does what at home. Mina, Theo and Ravi share the work.")
CHORES = {"Bins out": ["Theo", "Wednesday", False], "Vacuum the stairs": ["Mina", "Saturday", False], "Water the plants": ["Ravi", "Sunday", True],
          "Clean the oven": ["Theo", "this month", False], "Change the sheets": ["Mina", "Sunday", False]}


@chores.tool(annotations=READ)
def list_chores(person: str = "") -> str:
    """Open and done chores, for everyone or one person."""
    return rows(f"[{'x' if done else ' '}] {c}: {who}, {day}" for c, (who, day, done) in CHORES.items() if has(person, who))


@chores.tool(annotations=WRITE)
def mark_done(chore: str) -> str:
    """Tick off a chore that is finished."""
    pick(CHORES, chore, "chore")[2] = True
    return f"{chore} is done."


@chores.tool(annotations=WRITE)
def add_chore(chore: str, person: str, day: str) -> str:
    """Add something that has to be done at home."""
    CHORES[chore] = [person, day, False]
    return f"{person} does {chore}, {day}."


@chores.tool(annotations=WRITE)
def assign_chore(chore: str, person: str) -> str:
    """Give a chore to somebody else."""
    pick(CHORES, chore, "chore")[0] = person
    return f"{chore} is {person}'s now."


@chores.tool(annotations=READ)
def streaks() -> str:
    """Who has done all their chores for how many weeks."""
    return "- Mina: 6 weeks\n- Ravi: 2 weeks\n- Theo: starting again"


@chores.tool(annotations=DANGER)
def clear_done() -> str:
    """Remove all chores that are ticked off."""
    done = [c for c, v in CHORES.items() if v[2]]
    for c in done:
        del CHORES[c]
    return f"Removed {len(done)}."
