"""The other five of the demo's MCP servers: Trips, Photos, Weather, Postbox and Workbench. All people and data are invented."""

from __future__ import annotations

import asyncio

from mcp.server.fastmcp import Image

from .demo_kit import DANGER, READ, WRITE, has, pick, rows, server, sunset

# ==================================================================== Trips

trips = server("Trips", "Journeys: plans, places and packing lists.\n\nTrain times come from another service that is often away. Say so instead of guessing.")
TRIPS = {"Lakes in May": ["9 to 16 May", ["Lindau", "Bregenz", "Meersburg"]], "Weekend in Ghent": ["3 to 5 October", ["Ghent", "Bruges"]],
         "Winter cabin": ["27 December to 2 January", ["Harbach"]]}
PLACES = ["Lindau: old harbour, lighthouse", "Ghent: castle, light festival", "Harbach: cabin, sledging hill", "Bruges: canals, belfry"]


@trips.tool(annotations=READ)
def list_trips() -> str:
    """All journeys with their dates."""
    return rows(f"{n}: {when}" for n, (when, _) in TRIPS.items())


@trips.tool(annotations=READ)
def get_trip(trip: str) -> str:
    """One journey, stop by stop."""
    when, stops = pick(TRIPS, trip, "trip")
    return f"{trip}, {when}\n" + rows(stops)


@trips.tool(annotations=READ)
def search_places(query: str) -> str:
    """Search saved places and sights."""
    return rows(p for p in PLACES if has(query, p))


@trips.tool(annotations=READ)
def train_times(start: str, end: str, day: str) -> str:
    """Look up trains between two places."""
    raise RuntimeError("The timetable service doesn't answer. Try again later.")


@trips.tool(annotations=READ)
def packing_list(trip: str) -> str:
    """What to pack for a journey."""
    pick(TRIPS, trip, "trip")
    return "- passports\n- rain jackets\n- chargers\n- the blue thermos\n- a book each"


@trips.tool(annotations=WRITE)
def add_stop(trip: str, place: str) -> str:
    """Add a place to a journey."""
    pick(TRIPS, trip, "trip")[1].append(place)
    return f"{place} is on the way now."


@trips.tool(annotations=WRITE)
def share_trip(trip: str, person: str) -> str:
    """Send a journey's plan to somebody."""
    pick(TRIPS, trip, "trip")
    return f"{person} can see {trip}."


@trips.tool(annotations=DANGER)
def cancel_trip(trip: str) -> str:
    """Cancel a journey and delete its plan."""
    pick(TRIPS, trip, "trip")
    del TRIPS[next(k for k in TRIPS if k.lower() == trip.lower())]
    return f"{trip} is cancelled."


# ==================================================================== Photos

photos = server("Photos", "The family's pictures, by day, place and person.")
SHOTS = {"p101": "Evening over the hill, Lindau, May", "p102": "Mina on the ferry, Bregenz, May", "p103": "Theo and the big pumpkin, October",
         "p104": "Ravi's birthday cake, March", "p105": "The harbour at night, Lindau, May"}
ALBUMS = {"Lakes": ["p101", "p102", "p105"], "Autumn": ["p103"]}


@photos.tool(annotations=READ)
def search_photos(query: str, limit: int = 20) -> str:
    """Search pictures by what is on them, place, person or month."""
    return rows([f"{i}: {t}" for i, t in SHOTS.items() if has(query, t)][:limit])


@photos.tool(annotations=READ)
def get_photo(id: str) -> list:
    """Look at one picture."""
    return [pick(SHOTS, id, "picture"), Image(data=sunset(), format="png")]


@photos.tool(annotations=READ)
def list_albums() -> str:
    """All albums and how many pictures they hold."""
    return rows(f"{a}: {len(p)}" for a, p in ALBUMS.items())


@photos.tool(annotations=READ)
async def find_duplicates() -> str:
    """Look through all pictures for doubles. Takes a while."""
    await asyncio.sleep(6)
    return "2 doubles: p102 and p188, p104 and p251."


@photos.tool(annotations=WRITE)
def create_album(name: str, pictures: list[str] | None = None) -> str:
    """Make a new album."""
    ALBUMS[name] = pictures or []
    return f"Made {name}."


@photos.tool(annotations=WRITE)
def add_to_album(album: str, pictures: list[str]) -> str:
    """Put pictures in an album."""
    pick(ALBUMS, album, "album").extend(pictures)
    return f"{album} has {len(pick(ALBUMS, album, 'album'))} pictures."


@photos.tool(annotations=DANGER)
def delete_photos(ids: list[str]) -> str:
    """Delete pictures for good."""
    for i in ids:
        pick(SHOTS, i, "picture")
    for i in ids:
        SHOTS.pop(i, None)
    return f"Deleted {len(ids)}."


# ==================================================================== Weather

weather = server("Weather", "The sky over the places you saved.")
SKY = {"Lindau": ("4°, light rain", "rain until noon, then dry"), "Ghent": ("7°, cloudy", "windy, dry"), "Harbach": ("-3°, snow", "10 cm of new snow")}


@weather.tool(annotations=READ)
def current(place: str) -> str:
    """The weather in a place right now."""
    return f"{place}: {pick(SKY, place, 'place')[0]}"


@weather.tool(annotations=READ)
def forecast(place: str, days: int = 3) -> str:
    """What the weather will be like in the next days."""
    return f"{place}, next {days} days: {pick(SKY, place, 'place')[1]}"


@weather.tool(annotations=READ)
def rain_radar(place: str) -> str:
    """When it will rain in the next two hours."""
    pick(SKY, place, "place")
    return f"{place}: a shower in about 40 minutes, 15 minutes long."


@weather.tool(annotations=READ)
def frost_warning() -> str:
    """Places where it will freeze tonight."""
    return "Harbach: -7° tonight."


@weather.tool(annotations=READ)
def sun_times(place: str) -> str:
    """Sunrise and sunset today."""
    pick(SKY, place, "place")
    return "Up 08:04, down 16:31."


@weather.tool(annotations=WRITE)
def save_place(place: str) -> str:
    """Add a place to watch."""
    SKY[place] = ("8°, clear", "stays clear")
    return f"Watching {place}."


# ==================================================================== Postbox

postbox = server("Postbox", "Mail: read, answer and tidy up.\n\nNever send without showing the text to the user first.")
MAIL = {"m1": ["Priya", "Dinner on Friday?", "Shall we cook together on Friday? I'd bring dessert.", "Inbox"],
        "m2": ["City library", "Your loan ends soon", "Clockmaker's Winter is due on Monday.", "Inbox"],
        "m3": ["Theo", "Keys", "I left the spare keys with Mina.", "Inbox"],
        "m4": ["Lamp shop", "Your order is on its way", "Order 2209 arrives on Thursday.", "Orders"]}


@postbox.tool(annotations=READ)
def search_mail(query: str, folder: str = "") -> str:
    """Search messages by sender, subject or words in them."""
    return rows(f"{i}: {who}, {subject}" for i, (who, subject, text, box) in MAIL.items() if has(query, who, subject, text) and has(folder, box))


@postbox.tool(annotations=READ)
def read_message(id: str) -> str:
    """Open one message."""
    who, subject, text, _ = pick(MAIL, id, "message")
    return f"From {who}: {subject}\n\n{text}"


@postbox.tool(annotations=READ)
def list_unread() -> str:
    """Messages that haven't been opened."""
    return rows(f"{i}: {MAIL[i][0]}, {MAIL[i][1]}" for i in ("m1", "m3") if i in MAIL)


@postbox.tool(annotations=WRITE)
def send_mail(to: str, subject: str, text: str) -> str:
    """Write and send a new message."""
    return f"Sent to {to}: {subject}"


@postbox.tool(annotations=WRITE)
def reply(id: str, text: str) -> str:
    """Answer a message."""
    return f"Answered {pick(MAIL, id, 'message')[0]}."


@postbox.tool(annotations=WRITE)
def move_to_folder(id: str, folder: str) -> str:
    """Put a message in another folder."""
    pick(MAIL, id, "message")[3] = folder
    return f"Moved to {folder}."


@postbox.tool(annotations=DANGER)
def trash_message(id: str) -> str:
    """Throw a message away."""
    pick(MAIL, id, "message")
    del MAIL[id]
    return "It's in the trash."


@postbox.tool(annotations=DANGER)
def empty_spam() -> str:
    """Delete everything in the spam folder."""
    return "Deleted 41 messages."


# ==================================================================== Workbench

workbench = server("Workbench", "Your code projects: tests, builds, logs and time spent.\n\nRun the tests before a build, and never deploy on a red build.")
PROJECTS = {"birdhouse": "a shop for nest boxes, tests green", "tide-clock": "a clock for tides, 2 tests red", "paper-boat": "a tiny game, tests green"}


@workbench.tool(annotations=READ)
def list_projects() -> str:
    """All projects and how they are doing."""
    return rows(f"{n}: {t}" for n, t in PROJECTS.items())


@workbench.tool(annotations=WRITE)
async def run_tests(project: str, only: str = "") -> str:
    """Run a project's tests."""
    pick(PROJECTS, project, "project")
    await asyncio.sleep(1)
    return "58 passed in 0.9 s" if project != "tide-clock" else "56 passed, 2 failed: test_spring_tide, test_leap_day"


@workbench.tool(annotations=WRITE)
async def build(project: str, target: str = "release") -> str:
    """Build a project."""
    pick(PROJECTS, project, "project")
    await asyncio.sleep(0.6)
    return f"Built {project} ({target}) in 0.6 s."


@workbench.tool(annotations=READ)
def read_log(project: str, lines: int = 40) -> str:
    """The last lines of a project's log."""
    pick(PROJECTS, project, "project")
    return "\n".join(f"10:{n // 60:02}:{n % 60:02} request {4000 + n} answered in {12 + n * 7 % 40} ms" for n in range(min(lines, 3000)))


@workbench.tool(annotations=READ)
def list_branches(project: str) -> str:
    """The branches of a project."""
    pick(PROJECTS, project, "project")
    return "- main\n- new-checkout\n- fix-leap-day"


@workbench.tool(annotations=WRITE)
def start_timer(project: str) -> str:
    """Start counting time for a project."""
    pick(PROJECTS, project, "project")
    return f"The clock runs for {project}."


@workbench.tool(annotations=WRITE)
def stop_timer() -> str:
    """Stop counting time."""
    return "Stopped at 1 h 12 min."


@workbench.tool(annotations=DANGER)
def deploy(project: str, version: str) -> str:
    """Put a version of a project live."""
    pick(PROJECTS, project, "project")
    return f"{project} {version} is live."


@workbench.tool(annotations=DANGER)
def wipe_cache(project: str) -> str:
    """Delete a project's build cache."""
    pick(PROJECTS, project, "project")
    return "Freed 1.2 GB."
