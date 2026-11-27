from agent.auth import verify_user


def test_signin_header_is_accepted(monkeypatch):
    monkeypatch.delenv("BOIRQ_APP_TOKENS", raising=False)
    ident = verify_user({"X-MS-CLIENT-PRINCIPAL-NAME": "me@x.nl"})
    assert (ident.source, ident.user) == ("signin", "me@x.nl")


def test_typed_token_must_match(monkeypatch):
    monkeypatch.setenv("BOIRQ_APP_TOKENS", "abc, def")
    assert verify_user({}, " def ").source == "token"
    assert verify_user({}, "nope") is None
    assert verify_user({}, "") is None


def test_no_configured_tokens_denies_everyone(monkeypatch):
    monkeypatch.delenv("BOIRQ_APP_TOKENS", raising=False)
    assert verify_user({}, "anything") is None
