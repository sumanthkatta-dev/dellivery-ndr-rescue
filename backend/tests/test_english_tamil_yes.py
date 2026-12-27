"""Short English and Tamil (in English letters) replies that are a yes to what we asked."""

import pytest

from test_eval_flow import booked, empty_database  # noqa: F401
from test_spoken_yes import MONDAY, talk, writes

YES = ["yea", "yea thats fine", "yessir", "yes sir", "sounds right", "thats fine",
       "works for me", "yes do that", "aama", "aama correct", "seri"]
ALSO = ["Yea, that's fine.", "yea that’s fine 👍", "Yes sir!"]
TURNED = ["{}?", "{} but", "{} not", "not {}", "{} tuesday", "{} morning", "{} zzz"]


@pytest.mark.parametrize("text", YES + ALSO)
def test_it_books(text):
    async def scenario(fake, said):
        assert "Is that right" in await said("monday evening")
        await said(text)
        assert booked(fake) == [MONDAY] and writes(fake) == ["reattempt"]

    talk(scenario)


@pytest.mark.parametrize("text", YES + ALSO)
def test_it_confirms_a_return(text):
    async def scenario(fake, said):
        await said("cancel the order")
        await said(text)
        assert writes(fake) == ["rto"]

    talk(scenario)


@pytest.mark.parametrize("first", ["monday evening", "cancel the order"])
@pytest.mark.parametrize("turned", TURNED)
@pytest.mark.parametrize("text", YES)
def test_with_anything_more_it_is_not_a_yes(text, turned, first):
    async def scenario(fake, said):
        await said(first)
        await said(turned.format(text))
        assert writes(fake) == []

    talk(scenario)


@pytest.mark.parametrize("text", YES)
def test_it_does_nothing_when_we_asked_for_no_yes(text):
    async def scenario(fake, said):
        await said(text)
        assert fake.posts() == []

    talk(scenario)
