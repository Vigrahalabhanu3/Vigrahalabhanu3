"""Render a contribution card from GitHub's calendar, without hosted image widgets."""
import datetime as dt
import html
import json
import os
import pathlib
import urllib.request
from html.parser import HTMLParser

USER = os.environ.get("PROFILE_USER", "Vigrahalabhanu3")
TODAY = dt.datetime.now(dt.timezone.utc).date()
START = TODAY - dt.timedelta(days=364)
COLORS = ("#1E293B", "#164E63", "#0891B2", "#22D3EE", "#A5F3FC")


def request(url, payload=None, token=None):
    headers = {"User-Agent": "github-profile-calendar", "Accept": "application/json" if payload else "text/html"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if payload:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=json.dumps(payload).encode() if payload else None, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as response:
        return response.read().decode()


def graph_calendar():
    query = """query($login:String!, $from:DateTime!, $to:DateTime!) {
      user(login:$login) {
        contributionsCollection(from:$from,to:$to) {
          contributionCalendar {
            weeks { contributionDays { date contributionCount contributionLevel } }
          }
        }
      }
    }"""
    levels = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2, "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}
    token = os.environ.get("GH_TOKEN")
    if not token:
        raise ValueError("No GraphQL token")
    payload = {"query": query, "variables": {"login": USER, "from": str(START) + "T00:00:00Z", "to": str(TODAY) + "T23:59:59Z"}}
    data = json.loads(request("https://api.github.com/graphql", payload, token))
    if data.get("errors"):
        raise ValueError("GitHub GraphQL returned errors")
    weeks = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    return {d["date"]: (int(d["contributionCount"]), levels[d["contributionLevel"]]) for w in weeks for d in w["contributionDays"]}


class CalendarParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.days = {}
        self.ids = {}
        self.counts = {}
        self.tooltip = None
        self.parts = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "data-date" in a and "data-level" in a:
            day = a["data-date"]
            self.days[day] = (None, int(a["data-level"]))
            if a.get("id"):
                self.ids[a["id"]] = day
        if tag == "tool-tip" and a.get("for"):
            self.tooltip = a["for"]
            self.parts = []

    def handle_data(self, data):
        if self.tooltip:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "tool-tip" and self.tooltip:
            import re
            label = " ".join(self.parts).strip()
            m = re.search(r"([\d,]+) contribution", label)
            if m:
                self.counts[self.tooltip] = int(m.group(1).replace(",", ""))
            elif "No contributions" in label:
                self.counts[self.tooltip] = 0
            self.tooltip = None


def public_calendar():
    parser = CalendarParser()
    parser.feed(request(f"https://github.com/users/{USER}/contributions?from={START}&to={TODAY}"))
    for key, day in parser.ids.items():
        if key in parser.counts:
            parser.days[day] = (parser.counts[key], parser.days[day][1])
    return parser.days


def normalize(raw):
    dates = [START + dt.timedelta(days=i) for i in range(365)]
    if any(str(day) not in raw for day in dates):
        raise ValueError("Contribution calendar is incomplete")
    return [(day, *raw[str(day)]) for day in dates]


def measure(days):
    active = [count > 0 if count is not None else level > 0 for _, count, level in days]
    longest = run = 0
    for yes in active:
        run = run + 1 if yes else 0
        longest = max(longest, run)
    # An unfinished day does not break yesterday's current streak.
    current = 0
    for yes in reversed(active if active[-1] else active[:-1]):
        if not yes:
            break
        current += 1
    total = sum(count for _, count, _ in days) if all(count is not None for _, count, _ in days) else None
    return total, sum(active), current, longest


def render(days, source, dark=False):
    _, _, current, longest = measure(days)
    text = "#E2E8F0" if dark else "#0F172A"
    muted = "#94A3B8" if dark else "#64748B"
    blue = "#93C5FD" if dark else "#2563EB"
    border = "#334155" if dark else "#E2E8F0"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="480" height="82" viewBox="0 0 480 82" role="img" aria-label="Current and longest contribution streak">
    <g font-family="system-ui, sans-serif">
      <path d="M240 10v51" stroke="{border}"/>
      <text x="120" y="29" fill="{blue}" font-size="26" font-weight="700" text-anchor="middle">{current} days</text>
      <text x="120" y="48" fill="{text}" font-size="12" text-anchor="middle">Current streak</text>
      <text x="360" y="29" fill="{text}" font-size="26" font-weight="700" text-anchor="middle">{longest} days</text>
      <text x="360" y="48" fill="{text}" font-size="12" text-anchor="middle">Longest streak</text>
      <text x="240" y="74" fill="{muted}" font-size="10" text-anchor="middle">Past 365 days · updated {TODAY} UTC</text>
    </g></svg>"""


def main():
    try:
        days = normalize(public_calendar())
        source = "GitHub public calendar"
    except Exception:
        days = normalize(graph_calendar())
        source = "GitHub GraphQL"
    for theme in ("light", "dark"):
        path = pathlib.Path(f"dist/streak-{theme}.svg")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render(days, source, dark=theme == "dark"), encoding="utf-8")
    print("Generated streak from", source)


if __name__ == "__main__":
    main()
