import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

from services import drug_search as ds

# Synthetic TEST FIXTURE rows (invented), not real medicine data.
ROWS = [("1", "Zetamol", "alphacetin", "analgesic", "uses A", False),
        ("2", "Zetamol Forte", "alphacetin", "analgesic", "uses B", False),
        ("3", "Hidden", "x", "y", "z", True),
        ("4", "Per_cent%Drug", "q", "w", "e", False),
        ("5", "   ", "q", "w", "e", False)]


@pytest.fixture()
def engine():
    e = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    with e.begin() as c:
        c.execute(text("attach database ':memory:' as masterdata"))
        c.execute(text("create table masterdata.drugs (id text, name text, generic_name text, drug_class text, "
                       "source text, url text, uses text, warnings text, before_taking text, dosage text, "
                       "side_effects text, interactions text, is_deleted boolean)"))
        for i, n, g, d, u, dele in ROWS:
            c.execute(text("insert into masterdata.drugs (id,name,generic_name,drug_class,uses,is_deleted) "
                           "values (:i,:n,:g,:d,:u,:x)"), dict(i=i, n=n, g=g, d=d, u=u, x=dele))
    return e


def test_search_prefix_first_and_excludes_deleted_and_blank(engine):
    r = ds.search_drugs(engine, "zeta")
    assert [x.name for x in r] == ["Zetamol", "Zetamol Forte"]
    assert ds.search_drugs(engine, "hidden") == [] and ds.search_drugs(engine, "   ") == []


def test_short_empty_and_nonexistent(engine):
    assert ds.search_drugs(engine, "z") == [] and ds.search_drugs(engine, "") == []
    assert ds.search_drugs(engine, "nonexistentdrug") == []


def test_generic_name_search(engine):
    assert len(ds.search_drugs(engine, "alphacetin")) == 2


def test_injection_and_wildcards_are_literal(engine):
    assert ds.search_drugs(engine, "' OR 1=1; DROP TABLE masterdata.drugs;--") == []
    assert ds.search_drugs(engine, "%%") == []          # % is escaped, not a wildcard
    assert [x.name for x in ds.search_drugs(engine, "per_cent")] == ["Per_cent%Drug"]
    assert ds.count_drugs(engine) == 4                   # table intact (deleted row excluded)


def test_get_drug_and_missing(engine):
    d = ds.get_drug(engine, "1")
    assert d["name"] == "Zetamol" and d["uses"] == "uses A" and d["dosage"] == ""
    assert ds.get_drug(engine, "999") is None and ds.get_drug(engine, "3") is None


def test_find_exact_names(engine):
    assert [x.name for x in ds.find_exact_names(engine, ["ZETAMOL", "noise", "ab"])] == ["Zetamol"]
    assert ds.find_exact_names(engine, []) == []
