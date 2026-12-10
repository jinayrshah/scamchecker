import pytest

from scamchecker.core.extract import extract, refang
from scamchecker.core.models import EntityKind


def values(text: str, kind: EntityKind) -> list[str]:
    return [e.value for e in extract(text) if e.kind == kind]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Visit https://www.onlinesbi.sbi/login now", "https://www.onlinesbi.sbi/login"),
        ("go to www.hdfcbank.com.", "http://www.hdfcbank.com"),
        ("update at sbi-kyc.xyz/update", "http://sbi-kyc.xyz/update"),
        ("hxxp://evil[.]com/path", "http://evil.com/path"),
        ("click bit.ly/3abcXYZ", "http://bit.ly/3abcXYZ"),
        ("login http://103.21.44.9/sbi", "http://103.21.44.9/sbi"),
        ("WWW.ICICIBANK.COM", "http://www.icicibank.com"),
        ("hdfc-kyc(.)in is the link", "http://hdfc-kyc.in"),
    ],
)
def test_url_positive(text: str, expected: str) -> None:
    assert expected in values(text, EntityKind.URL)


@pytest.mark.parametrize(
    "text",
    ["Rs.500 credited", "mail abc@gmail.com", "version 1.2.3.4 installed", "see you at 5.30"],
)
def test_url_negative(text: str) -> None:
    assert values(text, EntityKind.URL) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("pay to refund.help@ybl", "refund.help@ybl"),
        ("UPI: rahul123@okaxis", "rahul123@okaxis"),
        ("send to 9876543210@paytm", "9876543210@paytm"),
        ("VPA kbc.claim@ibl now", "kbc.claim@ibl"),
        ("pay customs_dept@oksbi.", "customs_dept@oksbi"),
        ("pay x.y-z@unknownbank", "x.y-z@unknownbank"),
    ],
)
def test_upi_positive(text: str, expected: str) -> None:
    assert values(text, EntityKind.UPI) == [expected]


@pytest.mark.parametrize(
    "text", ["write to help@sbi.co.in", "a@b", "meet @ 5pm", "follow @scamchecker on X"]
)
def test_upi_negative(text: str) -> None:
    assert values(text, EntityKind.UPI) == []


def test_email_extracted() -> None:
    assert values("write to help@sbi.co.in", EntityKind.EMAIL) == ["help@sbi.co.in"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("call 9876543210", "+919876543210"),
        ("call +91 98765 43210", "+919876543210"),
        ("call +91-98765-43210", "+919876543210"),
        ("call 09876543210", "+919876543210"),
        ("call 919876543210", "+919876543210"),
        ("whatsapp 987-654-3210", "+919876543210"),
        ("helpline 1800 123 4567", "18001234567"),
    ],
)
def test_phone_positive(text: str, expected: str) -> None:
    assert expected in values(text, EntityKind.PHONE)


@pytest.mark.parametrize(
    "text",
    [
        "Your OTP is 482913",
        "Aadhaar 1234 5678 9012",
        "order id 123456789012345",
        "call 5876543210",
        "amount 12345",
    ],
)
def test_phone_negative(text: str) -> None:
    assert values(text, EntityKind.PHONE) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("SEBI Reg No INA000012345", "INA000012345"),
        ("research analyst INH000001234", "INH000001234"),
        ("broker inz000031633", "INZ000031633"),
        ("reg: INA-000012345", "INA000012345"),
        ("PMS INP000005678", "INP000005678"),
    ],
)
def test_sebi_positive(text: str, expected: str) -> None:
    assert values(text, EntityKind.SEBI_REG) == [expected]


@pytest.mark.parametrize("text", ["INA12345", "INX000012345", "XINA000012345", "INA0000123456789"])
def test_sebi_negative(text: str) -> None:
    assert values(text, EntityKind.SEBI_REG) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("pay Rs 5,000 now", "5000"),
        ("pay ₹1,999", "1999"),
        ("win Rs. 2 lakh", "200000"),
        ("INR 1.5 crore", "15000000"),
        ("15,00,000 rupees", "1500000"),
        ("earn 5k rs daily", "5000"),
    ],
)
def test_amount_positive(text: str, expected: str) -> None:
    assert expected in values(text, EntityKind.AMOUNT)


@pytest.mark.parametrize("text", ["5000 people attended", "call 9876543210", "Rs.500 credited"])
def test_amount_negative(text: str) -> None:
    vals = values(text, EntityKind.AMOUNT)
    assert vals == [] or vals == ["500"]  # "Rs.500 credited" must not read "cr" as crore


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("earn 3% daily", "3% daily"),
        ("30% monthly returns", "30% monthly"),
        ("guaranteed 5% weekly profit", "5% weekly"),
        ("double your money in 10 days", "double your money"),
        ("12% per month", "12% per month"),
        ("हर महीने 20% रिटर्न", "20%"),
    ],
)
def test_return_claim_positive(text: str, expected: str) -> None:
    assert expected in values(text, EntityKind.RETURN_CLAIM)


@pytest.mark.parametrize("text", ["flat 50% off on shoes", "battery at 20%", "100% cotton shirt"])
def test_return_claim_negative(text: str) -> None:
    assert values(text, EntityKind.RETURN_CLAIM) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("download AnyDesk", "AnyDesk"),
        ("install teamviewer now", "TeamViewer"),
        ("Install the QuickLoan app", "QuickLoan"),
        ("download Cash Advance app today", "Cash Advance"),
        ("use RustDesk for support", "RustDesk"),
    ],
)
def test_app_positive(text: str, expected: str) -> None:
    assert expected in values(text, EntityKind.APP_NAME)


@pytest.mark.parametrize(
    "text", ["download the app from Play Store", "I love this app", "open the door"]
)
def test_app_negative(text: str) -> None:
    assert values(text, EntityKind.APP_NAME) == []


def test_refang() -> None:
    assert refang("hxxps://a[.]b(.)c") == "https://a.b.c"
