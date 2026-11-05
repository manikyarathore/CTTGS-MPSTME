from app.engine import ingest
from app.engine.sessions import clean_course, elective_label, parse_counts, pretty_label, strip_elective
from app.engine.settings import Settings
from conftest import ORIGINAL, SAMPLE


def test_parse_counts():
    assert parse_counts("DE-V Blockchain Technology (36 + 43(M) + 13 (MCA))") == (36, [("MBA Tech", 43), ("MCA", 13)])
    assert parse_counts("DE-1,2,3 Machine Learning(105)") == (105, [])
    assert parse_counts("Cloud Computing") == (None, [])


def test_elective_labels():
    assert elective_label("DE- II Data Mining") == "DE-2"
    assert elective_label("Elective1 Machine Learning (36)") == "DE-1"
    assert elective_label("Department Elective-VI") == "DE-6"
    assert elective_label("DE-1,2,3 Data mining(105)") == "DE-1,2,3"
    assert elective_label("OE-Introduction to VR and AR") is None
    assert elective_label("Design Thinking") is None
    assert strip_elective("DE- II Data Mining and Analytics") == "Data Mining and Analytics"
    assert clean_course("DE-IV Deep Learning (54 + 44(M))") == "DE-IV Deep Learning"
    assert pretty_label("DE-4") == "DE-IV"


def test_credit_rule():
    s = Settings()
    assert s.hours_from_credits(4) == (3, 2)
    assert s.hours_from_credits(3) == (3, 2)
    assert s.hours_from_credits(2) == (1, 2)
    assert s.hours_from_credits(1) == (0, 2)
    assert s.hours_from_credits(0) == (0, 0)


def test_detect_kinds():
    assert ingest.detect_kind(SAMPLE / "Classrooms_sample.xlsx") == "rooms"
    assert ingest.detect_kind(SAMPLE / "Labs_sample.xlsx") == "labs"
    assert ingest.detect_kind(SAMPLE / "Load_allocation_sample.xlsx") == "load"
    assert ingest.detect_kind(SAMPLE / "Faculty_availability_sample.xlsx") == "availability"
    assert ingest.detect_kind(ORIGINAL / "Load allocation 2023-24.xlsx") == "load"


def test_labs_reserved_and_grids():
    rep = []
    labs = ingest.read_labs(ORIGINAL / "Lab MPSTME _2026-27 ODD SEM.xlsx", Settings(), rep)
    codes = {l.code for l in labs}
    assert not codes & {"E.CC.201", "E.CC.301", "E.CC.701"}          # School of Commerce
    phys2 = next(l for l in labs if l.code == "PHYSICS LAB 2")
    assert phys2.restrict == "FY" and 0 < len(phys2.avail) < 60          # grid applied


def test_both_terms_build(inputs):
    from app.engine import sessions
    odd = sessions.build(inputs, Settings(term="ODD"))
    even = sessions.build(inputs, Settings(term="EVEN"))
    assert all(s.sem % 2 == 1 for s in odd.sessions)
    assert all(s.sem % 2 == 0 for s in even.sessions)
    assert len(odd.sessions) > 900 and len(even.sessions) > 300
