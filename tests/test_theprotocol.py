from jobtrawl.collectors.theprotocol import _salary


def test_salary_becomes_yearly_pln():
    monthly = {"to": 30000.0, "currency": "zł", "timeUnit": {"longForm": "miesięcznie"}}
    assert _salary(monthly) == (None, 360000, "PLN")
    hourly = {"from": 100, "to": 150, "currency": "zł", "timeUnit": {"longForm": "hourly"}}
    assert _salary(hourly) == (208000, 312000, "PLN")


def test_salary_with_unknown_unit_is_dropped():
    assert _salary({"to": 5, "currency": "zł", "timeUnit": {"longForm": "per task"}}) == (None, None, None)
    assert _salary(None) == (None, None, None)
