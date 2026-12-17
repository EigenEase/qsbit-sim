"""Toy decoder. Model two independent jobs starting at measurement submission."""


class Decoder:
    def __init__(self, config):
        self.definitions = {d["id"]: d["observables"] for d in config["decoders"]}
        self.options = config["options"]
        self.feed_forward = {
            (site["decoder"], site["observable"])
            for site in config["sites"]
            if any(use["kind"] == "branch" for use in site.get("consumers", []))
        }
        self.jobs = {}
        self.queries = {}

    def accept(self, event):
        session = event["core"], event["decoder"]
        if event["kind"] == "reset":
            for table in (self.jobs, self.queries):
                for key in list(table):
                    if key[:2] == session:
                        del table[key]
            return True
        instance = (*session, event["instance"])
        if event["kind"] == "measurement":
            for target in self.definitions[event["decoder"]]:
                if target["packet"] == event["tag"]:
                    bit = bool((event["data"] >> target["bit"]) & 1)
                    consumed = (event["decoder"], target["id"]) in self.feed_forward
                    delay = self.options["branch_latency" if consumed else "output_latency"]
                    self.jobs[(*instance, target["id"])] = event["tick"] + delay, bit
        else:
            self.queries[(*instance, event["observable"])] = event["id"]
        return True

    def advance(self, tick):
        responses = []
        for key, request in list(self.queries.items()):
            ready, flip = self.jobs[key]
            if ready <= tick:
                responses.append((request, flip))
                del self.queries[key]
        wakeup = min((ready for ready, _ in self.jobs.values() if ready > tick), default=None)
        return wakeup, responses
