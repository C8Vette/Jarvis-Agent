from sentinel.attention import AttentionQueue


def test_important_outside_quiet_shows_bubble_and_stays_amber():
    q = AttentionQueue()
    b = q.add("Claude needs your OK", important=True, quiet=False)
    assert (b.text, b.seconds, b.amber) == ("Claude needs your OK", 8.0, True)
    assert q.amber and q.waiting_count == 1


def test_click_shows_newest_then_next_and_clears():
    q = AttentionQueue(); q.add("one", True, False); q.add("two", True, False)
    b = q.click(); assert (b.text, b.more_waiting) == ("two", 1)
    b = q.click(); assert (b.text, b.more_waiting) == ("one", 0)
    assert q.click() is None and not q.amber


def test_dismiss_removes_newest_without_bubble():
    q = AttentionQueue(); q.add("one", True, False); q.add("two", True, False); q.dismiss()
    assert q.waiting_messages() == ["one"]


def test_ordinary_outside_quiet_is_brief_and_not_amber():
    q = AttentionQueue(); b = q.add("fyi", False, False)
    assert b.seconds == 4.0 and not b.amber and not q.amber and q.badge_count == 0


def test_quiet_holds_everything_silently_then_delivers():
    q = AttentionQueue()
    assert q.add("fyi", False, quiet=True) is None
    assert q.add("urgent", True, quiet=True) is None
    assert q.amber and q.badge_count == 2
    assert [(b.text, b.amber) for b in q.end_quiet()] == [("fyi", False), ("urgent", True)]
    assert q.waiting_count == 1 and q.badge_count == 1
