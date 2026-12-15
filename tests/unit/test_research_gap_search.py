"""One more search for each gap the ranker named, and nothing when it named none."""

from __future__ import annotations

from typing import cast

from thoth.application.services.research_retrieval import GAP_HITS_PER_QUERY, gap_hits
from thoth.domain.enums import AuthorityState, CutoffState, SupportState, VerificationState
from thoth.domain.evidence import EvidenceSpan, SourceLocator
from thoth.domain.evidence_requirements import EvidenceRanking
from thoth.domain.research_execution import ResearchBoundary, ResearchWork
from thoth.domain.research_request import RevisionRef


def _span(index: int, text: str) -> EvidenceSpan:
    return EvidenceSpan(
        span_id=f"span:{index}",
        project_id="project:synthetic",
        artifact_id="artifact:datasheet",
        source_version_id="source-version:datasheet",
        locator=SourceLocator(page=1, line=index + 1),
        exact_text=text,
        text_sha256="b" * 64,
        extraction_method="fixture",
        support_state=SupportState.EXTRACTED,
        authority_state=AuthorityState.INFORMAL,
        verification_state=VerificationState.SCHEMA_VALID,
        cutoff_state=CutoffState.ELIGIBLE,
    )


PROSE = _span(0, "The transmitter output power and receiver noise figure set the radar's range.")
OTHER = _span(1, "The device supports cascading of several transceivers for imaging radar.")
ROW = _span(2, "Output power 13.5 dBm")
NOISE = _span(3, "Noise figure 12 dB")
SOURCE = (PROSE, OTHER, ROW, NOISE)


def _work() -> ResearchWork:
    ref = RevisionRef(
        project_id="project:synthetic",
        entity_type="THREAD",
        entity_id="request:synthetic",
        revision_id="revision:synthetic",
        revision_digest="0" * 64,
        schema_version="2.0.0",
    )
    return ResearchWork(ref, "Synthetic question", cast(ResearchBoundary, object()))


def test_no_phrase_leaves_the_ranking_and_the_candidates_as_they_were() -> None:
    work = _work()
    ranked = EvidenceRanking(ordered_span_ids=(PROSE.span_id,), rationale="r")
    candidates = (PROSE, OTHER)
    assert gap_hits(work, ranked, candidates, SOURCE) == ((PROSE.span_id,), candidates)
    assert "gap_search" not in work.context


def test_each_phrase_adds_the_rows_the_first_search_left_out_in_front_once() -> None:
    work = _work()
    ranked = EvidenceRanking(
        ordered_span_ids=(PROSE.span_id,),
        rationale="r",
        gap_queries=("output power dBm", "noise figure dB", " output power dBm "),
    )
    ranking, candidates = gap_hits(work, ranked, (PROSE, OTHER), SOURCE)
    # The ranked prose also matches both phrases; it is not added a second time.
    assert ranking[-1] == PROSE.span_id and ranking.count(PROSE.span_id) == 1
    assert {ROW.span_id, NOISE.span_id} <= set(ranking[:-1])
    assert len(ranking) == len(set(ranking))
    assert [s.span_id for s in candidates[:2]] == [PROSE.span_id, OTHER.span_id]
    ids = [s.span_id for s in candidates]
    assert {ROW.span_id, NOISE.span_id} <= set(ids) and len(ids) == len(set(ids))
    record = cast(dict[str, object], work.context["gap_search"])
    queries = cast(list[dict[str, object]], record["queries"])
    assert [q["query"] for q in queries] == ["output power dBm", "noise figure dB"]
    assert ROW.span_id in cast(list[str], queries[0]["added_refs"])
    assert record["per_query"] == GAP_HITS_PER_QUERY


def test_one_phrase_adds_at_most_the_per_query_limit() -> None:
    rows = tuple(_span(10 + i, f"Output power {i} dBm at channel {i}") for i in range(9))
    ranked = EvidenceRanking(ordered_span_ids=(), rationale="r", gap_queries=("output power",))
    ranking, _ = gap_hits(_work(), ranked, (), rows)
    assert len(ranking) == GAP_HITS_PER_QUERY
