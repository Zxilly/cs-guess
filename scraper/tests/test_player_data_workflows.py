from pathlib import Path


ROOT = Path(__file__).parents[2]


def test_refresh_preserves_conflicted_candidate_before_opening_review_pr():
    workflow = (ROOT / ".github/workflows/refresh-player-data.yml").read_text(
        encoding="utf-8"
    )

    quality_step = workflow.split("- name: Collect data quality", 1)[1].split(
        "- name: Summarize refresh", 1
    )[0]
    assert "--fail-on-critical" not in quality_step
    assert "audit-report.json" in quality_step
    assert 'tags+=(--tag "${SNAPSHOT_IMAGE}:latest")' in workflow
    assert "scraper/player-data-candidate.json" in workflow
    artifact_step = workflow.split("- name: Upload review reports", 1)[1].split(
        "- name: Publish candidate snapshot to GHCR", 1
    )[0]
    assert "scraper/data/cs_guess.sqlite" in artifact_step
    assert "scraper/data/players.game.json" in artifact_step
    assert "src/data/players.generated.json" in artifact_step
    assert (
        'branch="automation/player-data-refresh-${GITHUB_RUN_ID}-'
        '${GITHUB_RUN_ATTEMPT}"' in workflow
    )


def test_candidate_review_replays_decisions_without_refetching_providers():
    workflow = (ROOT / ".github/workflows/review-player-data.yml").read_text(
        encoding="utf-8"
    )

    assert "docker pull" in workflow
    assert "merge-reviewed" in workflow
    assert "cs-guess-scraper export" in workflow
    assert "quality" in workflow
    assert "--fail-on-critical" in workflow
    assert "git diff --exit-code" in workflow
    assert "cs-guess-scraper sync" not in workflow
    assert "github.event_name == 'push'" in workflow
    assert '--tag "${image}:latest"' in workflow
    artifact_step = workflow.split("- name: Upload review reports", 1)[1]
    assert "scraper/data/cs_guess.sqlite" in artifact_step
    assert "scraper/data/players.game.json" in artifact_step
    assert "src/data/players.generated.json" in artifact_step


def test_requested_major_ingest_must_pass_before_snapshot_and_review_pr():
    workflow = (ROOT / ".github/workflows/refresh-player-data.yml").read_text(
        encoding="utf-8"
    )
    guard, later = workflow.split("- name: Verify requested Major import", 1)[1].split(
        "- name: Collect data quality", 1
    )
    assert "inputs.source == 'liquipedia'" in guard
    assert "!inputs.skip_majors" in guard
    for metric in ("major_rows", "major_events", "major_appearances"):
        assert f"($major.{metric} // 0) > 0" in guard
    assert "$major.major_rejected_rows == 0" in guard
    assert "exit 1" in guard
    assert "- name: Publish candidate snapshot to GHCR" in later


def test_candidate_promotion_push_paths_require_a_data_change():
    workflow = (ROOT / ".github/workflows/review-player-data.yml").read_text(
        encoding="utf-8"
    )
    pull_request, push = workflow.split("  push:", 1)
    push = push.split("\npermissions:", 1)[0]
    assert "scraper/player-data-candidate.json" in push
    assert "src/data/players.generated.json" in push
    assert "scraper/reviewed-*.json" in push
    for path in (
        "scraper/cs_guess_scraper/store.py",
        "scraper/cs_guess_scraper/pipeline.py",
        ".github/workflows/review-player-data.yml",
    ):
        assert path in pull_request
        assert path not in push
