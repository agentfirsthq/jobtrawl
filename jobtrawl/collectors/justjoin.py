"""Just Join IT collector — Polish IT board (justjoin.it).

Uses the public Group One JSON API (no auth, no key). See _groupone.py for the
shared list/detail logic; this file just sets host + public URL prefix.
"""

from jobtrawl.collectors._groupone import GroupOneCollector


class JustJoinCollector(GroupOneCollector):
    name = "justjoin"
    host = "justjoin.it"
    url_prefix = "https://justjoin.it/job-offer/"
    limit_key = "justjoin_max"
