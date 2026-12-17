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


def render(days, source):
    total, active, current, longest = measure(days)
    metrics = [(f"{total:,}" if total is not None else str(active), "Contributions" if total is not None else "Active days"),
               (str(current), "Current streak · days"), (str(longest), "Longest streak · days")]
    elements = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 240" role="img" aria-labelledby="title">',
                '<title id="title">GitHub activity for the past 365 days</title>',
                '<rect x="1" y="1" width="958" height="238" rx="15" fill="#0B1120" stroke="#334155"/>',
                '<g font-family="system-ui, sans-serif">']
    for i, (value, label) in enumerate(metrics):
        x = 160 + i * 320
        color = "#C084FC" if i == 1 else "#22D3EE"
        elements += [f'<text x="{x}" y="48" text-anchor="middle" fill="{color}" font-size="32" font-weight="700">{value}</text>',
                     f'<text x="{x}" y="73" text-anchor="middle" fill="#CBD5E1" font-size="14">{html.escape(label)}</text>']
    offset = (days[0][0].weekday() + 1) % 7
    for i, (day, count, level) in enumerate(days):
        pos = i + offset
        x, y = 51 + (pos // 7) * 16, 94 + (pos % 7) * 16
        label = f"{day}: {count} contributions" if count is not None else f"{day}: activity level {level}"
        elements.append(f'<rect x="{x}" y="{y}" width="12" height="12" rx="2" fill="{COLORS[max(0,min(4,level))]}"><title>{html.escape(label)}</title></rect>')
    elements += [f'<text x="51" y="224" fill="#94A3B8" font-size="12">365-day calendar · {html.escape(source)} · refreshed {TODAY} UTC</text>', '</g></svg>']
    return "".join(elements)


def main():
    try:
        days = normalize(graph_calendar())
        source = "GitHub GraphQL"
    except Exception:
        days = normalize(public_calendar())
        source = "GitHub public calendar"
    path = pathlib.Path("dist/profile-activity.svg")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(days, source), encoding="utf-8")
    print("Generated contribution card from", source)


if __name__ == "__main__":
    main()
