from jobtrawl.detect.dev_role import is_dev_role


def test_product_area_tags_do_not_drop_developer_titles() -> None:
    assert is_dev_role("Senior React Full-stack Developer", ["ui/ux", "sales"])
    assert is_dev_role("Senior Data Engineer", ["qa"])


def test_titles_the_word_boundary_used_to_miss() -> None:
    assert is_dev_role("Software Developer_DAP")
    assert is_dev_role("Senior Data Engineers")
    assert is_dev_role("Programista Python (k/m)")
    assert is_dev_role("Tech Lead (Java)")


def test_non_dev_titles_stay_out() -> None:
    assert not is_dev_role("Product Designer", ["frontend"])
    assert not is_dev_role("QA Engineer")
    assert not is_dev_role("Sales Manager", ["engineering"])
    assert not is_dev_role("Swedish speaking customer support")
    assert not is_dev_role("")
