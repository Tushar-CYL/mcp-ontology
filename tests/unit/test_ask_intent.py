"""Ask chooses explain / query / out_of_scope — SQL only for query."""

from ontology.ask import intent


def test_explain_about_a_term():
    assert intent("tell me about geolocation") == "explain"
    assert intent("What is Customer Order?") == "explain"
    assert intent("describe the product tables") == "explain"


def test_business_rules_and_other_layers_are_out_of_scope():
    assert intent("what business rules do we have?") == "out_of_scope"
    assert intent("Which rules break on orders?") == "out_of_scope"
    assert intent("list our business rules") == "out_of_scope"
    assert intent("what is the certified metric revenue?") == "out_of_scope"
    assert intent("use the semantic layer") == "out_of_scope"
    assert intent("open the knowledge graph") == "out_of_scope"


def test_query_needs_numbers():
    assert intent("What is the total Payment Amount by Order Status?") == "query"
    assert intent("how many Customer Orders are canceled?") == "query"
    assert intent("average review score by seller state") == "query"


def test_short_name_is_explain():
    assert intent("geolocation") == "explain"
