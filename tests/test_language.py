from jobtrawl.detect.language import detect_language


def test_bare_english_titles_are_not_guessed_foreign():
    for title in ["DevOps Engineer", "Senior Node.js/Go Developer (AI)", "Data Analyst", "Scrum Master"]:
        assert detect_language(title, "") == "en", title


def test_bare_titles_with_markers_or_diacritics_stay_foreign():
    assert detect_language("Programista Java (K/M)", "") == "pl"
    assert detect_language("Główny inżynier oprogramowania", "") == "pl"


def test_description_still_decides():
    polish = "Szukamy doświadczonego programisty, który dołączy do naszego zespołu i będzie rozwijał aplikacje."
    assert detect_language("Frontend Developer", polish) == "pl"
