"""RocketJobs collector — Polish board (rocketjobs.pl), Group One backend.

Same API and schema as justjoin.it (see _groupone.py); only host and public
URL prefix differ.
"""

from jobtrawl.collectors._groupone import GroupOneCollector


class RocketJobsCollector(GroupOneCollector):
    name = "rocketjobs"
    host = "rocketjobs.pl"
    url_prefix = "https://rocketjobs.pl/oferta/"
    limit_key = "rocketjobs_max"
