from collections import defaultdict


def merge(findings):
    sources = {}
    hashes = set()
    repeats = 0
    for finding in sorted(findings, key=lambda row: (row["round_number"], row["key"])):
        for source in finding["sources"]:
            digest = source["fingerprint"]
            if source["id"] in sources or digest in hashes:
                repeats += 1
                continue
            sources[source["id"]] = source
            hashes.add(digest)
    return list(sources.values()), repeats


def markdown(question, findings):
    sources, duplicated = merge(findings)
    lines = ["# Watershed research brief", "", question, "", "## Evidence", ""]
    by_topic = defaultdict(list)
    for row in sources:
        link = f' [Report]({row["url"]})' if row["url"] else ""
        lines.append(f'- **{row["id"]}** · {row["publisher"]} · {row["date"]}. {row["text"]}{link}')
        by_topic[row["facet"].removesuffix("-followup")].append(row)
        if row["replaces"]:
            lines.append(f'  This report revises {row["replaces"]}.')
    if not sources:
        lines.append("No source was read.")
    gaps = sorted({row["facet"] for row in findings} - by_topic.keys())
    timeouts = [row["key"] for row in findings if row["outcome"] in {"timeout", "error"}]
    lines += ["", "## Open questions", ""]
    if gaps:
        lines += [f"- No usable evidence for {name}." for name in gaps]
    else:
        lines.append("Each requested topic has at least one source.")
    lines += [f"- Worker did not finish {key}." for key in timeouts]
    return "\n".join(lines) + "\n", [source["id"] for source in sources], duplicated, gaps
