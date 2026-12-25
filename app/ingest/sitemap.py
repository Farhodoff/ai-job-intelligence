from xml.etree import ElementTree


def parse_sitemap_locs(xml_text: str) -> list[str]:
    try:
        root = ElementTree.fromstring(xml_text)
    except ElementTree.ParseError:
        return []
    locs: list[str] = []
    for node in root.iter():
        if node.tag.endswith("loc") and node.text:
            locs.append(node.text.strip())
    return locs


def japan_dev_job_urls(locs: list[str]) -> list[str]:
    urls = []
    for loc in locs:
        if "/jobs/" in loc and loc.rstrip("/").count("/") >= 5:
            urls.append(loc)
    return urls


def tokyo_dev_job_urls(locs: list[str]) -> list[str]:
    return [loc for loc in locs if "/companies/" in loc and "/jobs/" in loc]
