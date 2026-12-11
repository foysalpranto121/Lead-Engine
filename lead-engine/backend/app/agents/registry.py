"""The eighteen agents of the Tower, top floor first. Those without a handler arrive in a later phase."""

from app.agents import (
    arif,
    farhan,
    imran,
    kabir,
    laila,
    maya,
    mithila,
    nadia,
    nusrat,
    rafi,
    rakib,
    rumi,
    sadia,
    sentinel,
    sumon,
    tania,
    tanvir,
    zara,
)
from app.agents.base import AgentSpec

SPECS: dict[str, AgentSpec] = {
    s.code: s
    for s in (
        AgentSpec("maya", "PH", 5, 1440, ("chief",), handler=maya.run),
        AgentSpec("farhan", "9", 5, 10080, ("analyze",), handler=farhan.run, paid=("openrouter",)),
        AgentSpec("rakib", "8", 4, 1440, handler=rakib.run),
        AgentSpec("laila", "7A", 7, 30, handler=laila.run),
        AgentSpec("imran", "7", 3, 15, handler=imran.run, paid=("brevo",), sends=True),
        AgentSpec("rumi", "6B", 7, 30, ("review",), handler=rumi.run, paid=("openrouter",)),
        AgentSpec("tania", "6A", 5, 30, ("design", "style"), handler=tania.run, paid=("openrouter",)),
        AgentSpec("sadia", "6", 3, 30, ("write",), handler=sadia.run, paid=("openrouter",)),
        AgentSpec("arif", "5", 3, 60, ("guide",), handler=arif.run, paid=("openrouter",)),
        AgentSpec("mithila", "4", 2, 30, ("score",), handler=mithila.run, paid=("openrouter", "hunter")),
        AgentSpec("kabir", "3A", 7, 120, handler=kabir.run, paid=("google_places", "hunter")),
        AgentSpec("tanvir", "3", 2, 30, handler=tanvir.run),
        AgentSpec("nadia", "2", 5, 1440, handler=nadia.run),
        AgentSpec("zara", "1A", 7, 360, handler=zara.run, paid=("google_places", "apify")),
        AgentSpec("rafi", "1", 2, 360, handler=rafi.run, paid=("apify", "google_places")),
        AgentSpec("nusrat", "G", 3, 15, ("classify_reply",), handler=nusrat.run, paid=("openrouter",)),
        AgentSpec("sentinel", "B1", 2, 60, handler=sentinel.run),
        AgentSpec("sumon", "B2", 7, 1440, handler=sumon.run),
    )
}
