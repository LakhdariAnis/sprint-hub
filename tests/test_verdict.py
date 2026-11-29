from hubd.model import Review
from hubd.vault import parse_body


def test_verdict_hours_line_is_read() -> None:
    _, review = parse_body("## Review\nverdict: approve\nhours: 0.5  # own time\ncomment:\n")
    assert review == Review(verdict="approve", hours=0.5)
