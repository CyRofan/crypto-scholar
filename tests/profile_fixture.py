"""Synthetic policy evidence for tests only."""


def profile(**updates):
    data = dict(
        edition="Synthetic edition",
        round="main",
        audience="researchers",
        similar=["synthetic paper"],
        timezone="UTC",
        supplement="same as paper",
        template_version="article fixture 1",
        engine="LaTeX",
        fonts="default",
        columns=1,
        appendix="optional",
        references="per page_scope",
        keywords="optional",
        classification="optional",
        ethics="review",
        conflict="pending",
        data="statement",
        links="public",
        filenames="paper.pdf",
        preprint="allowed",
        extension="declare",
        copyright="pending",
        artifacts="optional",
        ai_use=["writing"],
        ai_policy="disclose",
        disclosure="AI disclosure",
        mandatory="unknown",
        optional_costs="unknown",
        human_pending=["authorship"],
        template_files={},
    )
    data.update(updates)
    return data
