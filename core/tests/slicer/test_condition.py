import pytest

from cadai_core.slicer.condition import evaluate

CFG = {
    "printer_notes": "PRINTER_VENDOR_PRUSA3D\nPRINTER_MODEL_MK4S\nHF_NOZZLE\n",
    "nozzle_diameter": [0.4],
    "layer_height": 0.2,
    "name": "abc",
}


@pytest.mark.parametrize(
    ("expr", "want"),
    [
        ("nozzle_diameter[0]==0.4", True),
        ("nozzle_diameter[0]==0.6", False),
        ("nozzle_diameter[0]<0.5 and layer_height>=0.2", True),
        ("nozzle_diameter[0]>0.5 or layer_height==0.2", True),
        ("not (layer_height==0.2)", False),
        ("!(layer_height==0.3)", True),
        ('name=="abc"', True),
        ('name!="abc"', False),
        ("printer_notes=~/.*MK4S.*/", True),
        (
            "printer_notes=~/.*MK4S.*/ and nozzle_diameter[0]==0.4 and printer_notes!~/.*HF_NOZZLE.*/",
            False,
        ),
        # MK4 must not match MK4S: the char after "MK4" has to be a non-word character
        ("printer_notes=~/.*PRINTER_MODEL_MK4[^_a-zA-Z0-9].*/", False),
        ("printer_notes=~/.*PRINTER_MODEL_MK4S[^_a-zA-Z0-9].*/", True),  # "." spans newlines
        ("printer_notes=~/.*PRINTER_MODEL_MK4S_X.*/", False),
        ("true", True),
        ("false or true", True),
    ],
)
def test_decidable_expressions(expr, want):
    assert evaluate(expr, CFG) is want


@pytest.mark.parametrize(
    "expr",
    [
        "no_such_variable==1",
        "layer_height + 0.1 == 0.3",  # arithmetic is not implemented
        "nozzle_diameter[0] > 0 ? 1 : 0",  # ternary is not implemented
        "printer_notes=~/[/",  # broken regex
        "((",
        "nozzle_diameter[5]==0.4",  # index out of range -> variable unknown
    ],
)
def test_undecidable_is_unknown_not_false(expr):
    assert evaluate(expr, CFG) is None


def test_kleene_logic_keeps_what_is_known():
    # False and unknown is definitely False; True or unknown is definitely True.
    assert evaluate("nozzle_diameter[0]==9 and missing==1", CFG) is False
    assert evaluate("nozzle_diameter[0]==0.4 or missing==1", CFG) is True
    assert evaluate("nozzle_diameter[0]==0.4 and missing==1", CFG) is None
