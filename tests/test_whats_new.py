from crispclip import VERSION, whats_new


def test_shown_after_update_not_on_first_install():
    assert whats_new.should_show("1.1.0", "1.1.2")
    assert not whats_new.should_show("", "1.1.2")
    assert not whats_new.should_show("1.1.2", "1.1.2")


def test_notes_cover_versions_since_last_seen():
    versions = [v for v, _ in whats_new.notes_since("1.1.0", "1.1.2")]
    assert versions == ["1.1.2", "1.1.1"]
    assert VERSION in whats_new.NOTES  # every release must describe itself
