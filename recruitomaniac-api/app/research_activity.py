"""Private run metadata. Never store search queries, raw HTML or page bodies."""

from urllib.parse import urlsplit

SEARCH_LIMIT = 10
ACTION_LIMIT = 30


def search_count(research):
    # Older reports only recorded action names. Count even unconfirmed attempts.
    data = research or {}
    return data.get("searches", data.get("actions", []).count("search"))


def requeue(research):
    return {"status": "pending", "searches": search_count(research)}


class Activity:
    def __init__(self, searches, save):
        self.searches = searches
        self.save = save
        self.events = []
        self.plan = []

    def data(self):
        return {
            "searches": self.searches,
            "search_limit": SEARCH_LIMIT,
            "action_limit": ACTION_LIMIT,
            "events": self.events,
            "plan": self.plan,
        }

    def reserve_search(self):
        if self.searches >= SEARCH_LIMIT:
            return False
        # Commit under the worker's lease BEFORE sending. Timeouts still count.
        self.searches += 1
        self.save("search")
        return True

    def record(self, observation, urls):
        tool = observation["tool"]
        target = observation["input"]
        event = {"tool": tool, "number": observation["observation"]}
        if tool != "search" and 0 <= target < len(urls):
            event.update(target=target, domain=urlsplit(urls[target]).hostname)
        if "error" in observation:
            event["outcome"] = observation.get("detail", observation["error"])
        elif "text" in observation:
            event["outcome"] = f"{len(observation['text'])} characters read"
            event["domain"] = urlsplit(observation["url"]).hostname
        elif tool == "search":
            event["outcome"] = f"{len(observation['targets'])} results"
        else:
            event["outcome"] = observation.get("detail", "Checked")
        self.events.append(event)
