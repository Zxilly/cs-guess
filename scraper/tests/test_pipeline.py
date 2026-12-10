import json
from pathlib import Path

from cs_guess_scraper.pipeline import (
    group_liquipedia_major_records,
    run_sync,
    supplement_liquipedia_major_players,
    sync_liquipedia,
)
from cs_guess_scraper.store import PlayerStore

FIXTURES = Path(__file__).parent / "fixtures"
SCHEMA_PATH = Path(__file__).parents[1] / "schema.sql"


class FakeLiquipediaClient:
    def iter_player_pages(self):
        yield {
            "title": "S1mple",
            "wikitext": (FIXTURES / "liquipedia" / "s1mple.wiki").read_text(
                encoding="utf-8"
            ),
            "revid": 101,
            "timestamp": "2026-07-27T01:00:00Z",
        }
        yield {
            "title": "Not a player",
            "wikitext": "This category member has no player infobox.",
            "revid": 102,
            "timestamp": "2026-07-27T01:01:00Z",
        }

    def fetch_major_player_database(self):
        return {
            "title": "Majors/Player Database",
            "wikitext": "",
            "revid": 103,
            "timestamp": "2026-07-27T01:02:00Z",
        }


class FakeChineseFormerPlayerClient:
    def iter_player_pages(self):
        return iter(())

    def iter_chinese_former_player_pages(self):
        yield {
            "title": "MachineWJQ",
            "wikitext": (FIXTURES / "liquipedia" / "machinewjq.wiki").read_text(
                encoding="utf-8"
            ),
            "revid": 3410216,
            "timestamp": "2026-07-04T08:09:11Z",
        }


class FakePandaScoreClient:
    def iter_cs_players(self):
        yield {
            "source": "pandascore",
            "source_id": "777",
            "nickname": "s1mple-alt",
            "full_name": "Oleksandr Olehovych Kostyliev",
            "country_code": "UA",
            "birth_date": "1997-10-02",
            "age": 28,
            "image_url": "https://example.test/s1mple.png",
            "active": True,
            "current_team": {
                "source": "pandascore",
                "source_id": "99",
                "name": "BC.Game Esports",
            },
            "modified_at": "2026-07-27T00:00:00Z",
        }


class FakeBallDontLieClient:
    def iter_cs_players(self):
        yield {
            "source": "balldontlie",
            "external_id": "294",
            "nickname": "ZywOo",
            "full_name": "Mathieu Herbaut",
            "birth_date": "2000-11-09",
            "age": 25,
            "active": True,
            "current_team": {
                "source": "balldontlie",
                "external_id": "650",
                "name": "Vitality",
                "short_name": "VIT",
            },
            "pandascore_external_id": "18452",
        }


class FakeBo3Client:
    def iter_cs_players(self):
        yield {
            "source": "bo3",
            "source_id": "36613",
            "slug": "0samas",
            "nickname": "0SAMAS",
            "full_name": "Osama Orabi",
            "country_code": "PS",
            "birth_date": "2002-04-10",
            "image_url": "https://files.bo3.gg/0samas.webp",
            "active": True,
            "is_coach": False,
            "pandascore_external_id": None,
            "current_team": {
                "source": "bo3",
                "source_id": "3869",
                "slug": "jijiehao",
                "name": "JiJieHao",
            },
            "modified_at": "2026-07-27T08:31:15.331+08:00",
        }


def test_major_rows_are_grouped_into_store_events():
    events, rejected = group_liquipedia_major_records(
        [
            {
                "player_external_id": "ZywOo",
                "event_external_id": "BLAST/Major/2023",
                "event_name": "BLAST.tv Paris Major 2023",
                "game_title": "csgo",
                "starts_on": "2023-05-08",
                "team_external_id": "Team_Vitality",
                "team_name": "Team Vitality",
                "placement": "1",
                "participation_kind": "participant",
                "counts_toward_total": True,
            },
            {
                "player_external_id": "apEX",
                "event_external_id": "BLAST/Major/2023",
                "event_name": "BLAST.tv Paris Major 2023",
                "game_title": "csgo",
                "starts_on": "2023-05-08",
                "team_external_id": "Team_Vitality",
                "team_name": "Team Vitality",
                "placement": "1",
                "participation_kind": "participant",
                "counts_toward_total": True,
            },
            {
                "player_external_id": "unknown",
                "event_external_id": "Broken",
                "event_name": "Broken",
                "game_title": "cs2",
                "starts_on": None,
            },
        ]
    )

    assert rejected == 1
    assert len(events) == 1
    assert events[0]["external_id"] == "BLAST/Major/2023"
    assert events[0]["canonical_name"] == "BLAST.tv Paris Major 2023"
    assert [item["player_external_id"] for item in events[0]["appearances"]] == [
        "ZywOo",
        "apEX",
    ]
    assert events[0]["appearances"][0]["team"] == {
        "external_id": "Team_Vitality",
        "name": "Team Vitality",
    }


def test_liquipedia_sync_supplements_chinese_former_players(tmp_path):
    with PlayerStore(tmp_path / "players.sqlite3", schema_path=SCHEMA_PATH) as store:
        stats = sync_liquipedia(
            store,
            FakeChineseFormerPlayerClient(),
            include_majors=False,
        )
        store.merge_all()
        [record] = store.export_game_records()

    assert stats["chinese_former_players_seen"] == 1
    assert stats["chinese_former_players_stored"] == 1
    assert record["nickname"] == "MachineWJQ"
    assert record["role"] == "Unknown"
    assert "玩机器" in record["aliases"]


def test_run_sync_uses_real_store_merges_sources_and_writes_auditable_report(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "cs_guess_scraper.pipeline._now",
        lambda: "2026-07-27T03:00:00Z",
    )
    db_path = tmp_path / "players.sqlite3"
    output_path = tmp_path / "players.json"
    catalog_path = tmp_path / "players.generated.json"
    catalog_metadata_path = tmp_path / "players.generated.meta.json"
    report_path = tmp_path / "sync-report.json"

    with PlayerStore(db_path, schema_path=SCHEMA_PATH) as store:
        report = run_sync(
            store,
            liquipedia_client=FakeLiquipediaClient(),
            pandascore_client=FakePandaScoreClient(),
            output_path=output_path,
            catalog_output_path=catalog_path,
            catalog_metadata_output_path=catalog_metadata_path,
            report_path=report_path,
        )
        audit = store.audit()
        records = store.export_game_records()
        source_ids = store.connection.execute(
            "SELECT source, external_id FROM player_source_ids "
            "WHERE source IN ('liquipedia', 'pandascore') "
            "ORDER BY source"
        ).fetchall()
        runs = store.connection.execute(
            "SELECT source, status, records_seen FROM ingestion_runs ORDER BY source"
        ).fetchall()
        liquipedia_record = store.connection.execute(
            """
            SELECT fetched_at, source_modified_at, source_revision_id
            FROM source_records
            WHERE source = 'liquipedia' AND record_type = 'player'
            """
        ).fetchone()

    assert report["sources"]["liquipedia"]["seen"] == 2
    assert report["sources"]["liquipedia"]["stored"] == 1
    assert report["sources"]["liquipedia"]["errors"] == 1
    assert report["sources"]["pandascore"]["stored"] == 1
    assert report["merge"]["players_merged"] == 1
    assert audit["counts"]["players"] == 1
    assert [(row["source"], row["external_id"]) for row in source_ids] == [
        ("liquipedia", "S1mple"),
        ("pandascore", "777"),
    ]
    assert [(row["source"], row["status"]) for row in runs] == [
        ("liquipedia", "partial"),
        ("merge", "succeeded"),
        ("pandascore", "succeeded"),
    ]
    assert dict(liquipedia_record) == {
        "fetched_at": "2026-07-27T03:00:00Z",
        "source_modified_at": "2026-07-27T01:00:00Z",
        "source_revision_id": "101",
    }
    assert records[0]["nickname"] == "s1mple"
    assert records[0]["countryCode"] == "UA"
    assert records[0]["teamHistory"]
    assert json.loads(output_path.read_text(encoding="utf-8")) == records
    assert json.loads(catalog_metadata_path.read_text(encoding="utf-8")) == {
        "updatedAt": "2026-07-27T03:00:00Z"
    }
    assert json.loads(report_path.read_text(encoding="utf-8")) == report


def test_run_sync_replays_reviewed_identity_separation_before_auto_merge(
    tmp_path,
):
    with PlayerStore(
        tmp_path / "players.sqlite3",
        schema_path=SCHEMA_PATH,
    ) as store:
        left_id = store.upsert_source_player(
            "liquipedia",
            {
                "external_id": "Zero (Chinese player, born 1998)",
                "nickname": "Zero",
                "full_name": "Li Junqi",
                "country_code": "CN",
                "birth_date": "1998-08-13",
            },
        )
        right_id = store.upsert_source_player(
            "pandascore",
            {
                "source_id": "100",
                "nickname": "Zero",
                "full_name": "Li Junqi",
                "country_code": "CN",
                "birth_date": "1998-08-13",
            },
        )

        report = run_sync(
            store,
            reviewed_identity_separations=[
                {
                    "left": {
                        "source": "liquipedia",
                        "external_id": "Zero (Chinese player, born 1998)",
                    },
                    "right": {
                        "source": "pandascore",
                        "external_id": "100",
                    },
                    "basis": "reviewed as different people",
                }
            ],
        )

        assert (
            store.resolve_player_id(
                "liquipedia",
                "Zero (Chinese player, born 1998)",
            )
            == left_id
        )
        assert store.resolve_player_id("pandascore", "100") == right_id

    assert left_id != right_id
    assert report["identityReview"]["separations"]["separated"] == 1
    assert report["merge"]["players_merged"] == 0


def test_balldontlie_sync_links_verified_pandascore_id_and_fills_birth_date(
    tmp_path,
):
    with PlayerStore(
        tmp_path / "players.sqlite3",
        schema_path=SCHEMA_PATH,
    ) as store:
        player_id = store.upsert_source_player(
            "pandascore",
            {
                "source_id": "18452",
                "nickname": "ZywOo",
                "full_name": "Mathieu Herbaut",
                "country_code": "FR",
                "current_team": {
                    "source_id": "3455",
                    "name": "Vitality",
                },
            },
        )

        report = run_sync(
            store,
            balldontlie_client=FakeBallDontLieClient(),
        )
        player = store.audit(player_id)

    assert report["sources"]["balldontlie"]["stored"] == 1
    assert report["sources"]["balldontlie"]["linked_pandascore"] == 1
    assert player["player"]["birth_date"] == "2000-11-09"
    assert {(item["source"], item["external_id"]) for item in player["source_ids"]} >= {
        ("pandascore", "18452"),
        ("balldontlie", "294"),
    }


def test_balldontlie_sync_rejects_nickname_match_with_conflicting_legal_name(
    tmp_path,
):
    class ConflictingBallDontLieClient:
        def iter_cs_players(self):
            yield {
                "source": "balldontlie",
                "external_id": "4535",
                "nickname": "Koala",
                "full_name": "Fahad Khaled Alkadyan",
                "birth_date": "2002-08-01",
                "active": True,
                "current_team": {
                    "source": "balldontlie",
                    "external_id": "900",
                    "name": "Sharks",
                },
                "pandascore_external_id": "33530",
            }

    with PlayerStore(
        tmp_path / "players.sqlite3",
        schema_path=SCHEMA_PATH,
    ) as store:
        player_id = store.upsert_source_player(
            "pandascore",
            {
                "source_id": "33530",
                "nickname": "Koala",
                "full_name": "João Pedro",
            },
        )

        report = run_sync(
            store,
            balldontlie_client=ConflictingBallDontLieClient(),
        )

    assert report["sources"]["balldontlie"]["stored"] == 0
    assert report["sources"]["balldontlie"]["errors"] == 1
    assert store.resolve_player_id("pandascore", "33530") == player_id
    try:
        store.resolve_player_id("balldontlie", "4535")
    except KeyError:
        pass
    else:
        raise AssertionError("conflicting BALLDONTLIE identity was linked")


def test_bo3_sync_links_an_exact_profile_without_creating_a_duplicate(
    tmp_path,
):
    with PlayerStore(
        tmp_path / "players.sqlite3",
        schema_path=SCHEMA_PATH,
    ) as store:
        player_id = store.upsert_source_player(
            "liquipedia",
            {
                "source_id": "0SAMAS",
                "nickname": "0SAMAS",
                "full_name": "Osama Orabi",
                "country_code": "PS",
                "birth_date": "2002-04-10",
                "current_team": {
                    "source_id": "JiJieHao",
                    "name": "JiJieHao",
                },
                "roles": [{"kind": "weapon", "value": "rifler"}],
            },
        )

        report = run_sync(store, bo3_client=FakeBo3Client())
        audit = store.audit(player_id)

    assert report["sources"]["bo3"] == {
        "seen": 1,
        "stored": 1,
        "linked_pandascore": 0,
        "linked_exact_profile": 1,
        "unmatched": 0,
        "errors": 0,
        "error_details": [],
    }
    assert audit["player"]["birth_date"] == "2002-04-10"
    assert ("bo3", "36613") in {
        (item["source"], item["external_id"]) for item in audit["source_ids"]
    }
    assert report["audit"]["counts"]["players"] == 1


def test_bo3_current_coach_is_excluded_from_the_player_pool(tmp_path):
    class CoachBo3Client:
        def iter_cs_players(self):
            record = next(FakeBo3Client().iter_cs_players())
            yield {**record, "is_coach": True}

    with PlayerStore(
        tmp_path / "players.sqlite3",
        schema_path=SCHEMA_PATH,
    ) as store:
        player_id = store.upsert_source_player(
            "liquipedia",
            {
                "source_id": "0SAMAS",
                "nickname": "0SAMAS",
                "full_name": "Osama Orabi",
                "country_code": "PS",
                "birth_date": "2002-04-10",
                "current_team": {
                    "source_id": "JiJieHao",
                    "name": "JiJieHao",
                },
                "roles": [{"kind": "weapon", "value": "rifler"}],
            },
        )

        run_sync(store, bo3_client=CoachBo3Client())
        player = store.audit(player_id)["player"]

    assert player["is_coach"] == 1
    assert player["is_guessable"] == 0
    assert player["exclusion_reason"] == "not_player:coach"


def test_bo3_sync_removes_a_stale_team_without_hiding_the_player(tmp_path):
    class RecordsClient:
        def __init__(self, record):
            self.record = record

        def iter_cs_players(self):
            yield self.record

    current = {
        "source": "bo3",
        "source_id": "500",
        "slug": "known-player",
        "nickname": "known",
        "full_name": "Known Player",
        "country_code": "US",
        "birth_date": "2000-01-01",
        "active": True,
        "is_coach": False,
        "pandascore_external_id": "999",
        "current_team": {
            "source": "bo3",
            "source_id": "50",
            "slug": "old-team",
            "name": "Old Team",
            "start_value": "2024-01-01",
            "start_precision": "day",
        },
    }
    stale = {**current, "current_team": None}

    with PlayerStore(
        tmp_path / "players.sqlite3",
        schema_path=SCHEMA_PATH,
    ) as store:
        player_id = store.upsert_source_player(
            "pandascore",
            {
                "source_id": "999",
                "nickname": "known",
                "full_name": "Known Player",
                "country_code": "US",
                "birth_date": "2000-01-01",
                "roles": [{"kind": "weapon", "value": "rifler"}],
            },
        )
        run_sync(store, bo3_client=RecordsClient(current))
        assert store.export_game_records()[0]["currentTeam"]["name"] == "Old Team"

        run_sync(store, bo3_client=RecordsClient(stale))
        player = store.audit(player_id)["player"]
        record = store.export_game_records()[0]

    assert player["is_guessable"] == 1
    assert player["exclusion_reason"] is None
    assert record["currentTeam"] is None


def test_missing_major_players_are_fetched_by_known_title_and_linked(tmp_path):
    class KnownTitleClient:
        def iter_player_pages_by_titles(self, titles):
            assert titles == ["device"]
            yield {
                "title": "Dev1ce",
                "requested_titles": ["device"],
                "wikitext": """
                    {{Infobox player
                    |id=device
                    |name=Nicolai Hvilshøj Reedtz
                    |birth_date=1995-09-08
                    |country=Denmark
                    |status=active
                    }}
                """,
                "revid": 201,
                "timestamp": "2026-07-27T02:00:00Z",
            }

    with PlayerStore(tmp_path / "players.sqlite3", schema_path=SCHEMA_PATH) as store:
        result = supplement_liquipedia_major_players(
            store,
            KnownTitleClient(),
            [{"player_external_id": "device"}],
        )
        player_id = store.resolve_player_id("liquipedia", "device")

    assert result == {
        "requested": 1,
        "stored": 1,
        "errors": 0,
        "error_details": [],
    }
    assert player_id.startswith("player_")


def test_case_distinct_major_player_title_is_not_treated_as_existing(tmp_path):
    class CaseDistinctTitleClient:
        def iter_player_pages_by_titles(self, titles):
            assert titles == ["maLeK"]
            yield {
                "title": "maLeK",
                "requested_titles": ["maLeK"],
                "wikitext": """
                    {{Infobox player
                    |id=maLeK
                    |name=Damien Marcel
                    |birth_date=1986-06-08
                    |country=France
                    |status=retired
                    }}
                """,
                "revid": 202,
                "timestamp": "2026-07-30T02:00:00Z",
            }

    with PlayerStore(tmp_path / "players.sqlite3", schema_path=SCHEMA_PATH) as store:
        other_player_id = store.upsert_source_player(
            "liquipedia",
            {
                "external_id": "MaleK",
                "nickname": "maleK",
                "full_name": "Malek Bennouioua",
            },
        )
        result = supplement_liquipedia_major_players(
            store,
            CaseDistinctTitleClient(),
            [{"player_external_id": "maLeK"}],
            case_distinct_titles={"MaleK", "maLeK"},
        )
        coach_id = store.resolve_player_id("liquipedia", "maLeK")

    assert result["requested"] == 1
    assert result["stored"] == 1
    assert coach_id != other_player_id


def test_unreviewed_title_case_variant_reuses_existing_player(tmp_path):
    class UnexpectedFetchClient:
        def iter_player_pages_by_titles(self, titles):
            raise AssertionError(f"unexpected title fetch: {titles}")

    with PlayerStore(tmp_path / "players.sqlite3", schema_path=SCHEMA_PATH) as store:
        player_id = store.upsert_source_player(
            "liquipedia",
            {
                "external_id": "Centeks",
                "nickname": "centeks",
                "full_name": "Stian Ledal",
            },
        )
        result = supplement_liquipedia_major_players(
            store,
            UnexpectedFetchClient(),
            [{"player_external_id": "centeks"}],
        )

    assert result["requested"] == 0
    assert player_id


def test_sync_registers_platform_correction_before_fresh_source_matching(tmp_path):
    bad = "e96c714b-455b-43ea-a519-c3ab93e250f4"
    good = "ac784f9e-2975-4e9d-b3bc-f2b4a2e8c83b"
    steam = "76561198874893271"
    review = {
        "player": {"source": "liquipedia", "external_id": "tired73"},
        "overrides": {"platform_id_corrections": [{
            "source": "faceit", "incorrect_external_id": bad,
            "correct_external_id": good, "expected_steam_id": steam,
        }]},
        "evidence": [{"url": f"https://www.faceit.com/api/users/v1/users/{good}"}],
    }

    class Players:
        def iter_player_pages(self):
            # Legitimate rejected-ID owner is fetched first, before the reviewed player.
            for title, steam_id, faceit_id in (
                ("swirn", "76561199094651964", bad), ("tired73", steam, bad),
            ):
                yield {
                    "title": title,
                    "wikitext": "{{Infobox player\n|id=" + title
                    + "\n|name=" + title + " Person\n|country=Russia"
                    + "\n|birth_date=2000-01-01\n|steam64ID=" + steam_id
                    + "\n|faceitdb=" + faceit_id + "\n}}",
                }

    with PlayerStore(tmp_path / "players.sqlite3", schema_path=SCHEMA_PATH) as store:
        run_sync(store, liquipedia_client=Players(), include_majors=False,
                 reviewed_player_overrides=[review])
        target = store.resolve_player_id("liquipedia", "tired73")
        other = store.resolve_player_id("liquipedia", "swirn")
        assert target != other
        assert store.resolve_player_id("steam", steam) == target
        assert store.resolve_player_id("faceit", good) == target
        assert store.resolve_player_id("faceit", bad) == other
        assert store.audit(target)["player"]["full_name"] == "tired73 Person"
        assert store.audit(other)["player"]["full_name"] == "swirn Person"


def test_sync_corrects_restored_snapshot_before_another_player_import(tmp_path):
    bad = "e96c714b-455b-43ea-a519-c3ab93e250f4"
    good = "ac784f9e-2975-4e9d-b3bc-f2b4a2e8c83b"
    steam = "76561198874893271"
    review = {
        "player": {"source": "liquipedia", "external_id": "tired73"},
        "overrides": {"platform_id_corrections": [{
            "source": "faceit", "incorrect_external_id": bad,
            "correct_external_id": good, "expected_steam_id": steam,
        }]},
        "evidence": [{"url": f"https://www.faceit.com/api/users/v1/users/{good}"}],
    }

    class OtherPlayer:
        def iter_cs_players(self):
            yield {
                "source_id": "swirn", "nickname": "swirn", "full_name": "Other Person",
                "platform_ids": {"steam": "76561199094651964", "faceit": bad},
            }

    with PlayerStore(tmp_path / "players.sqlite3", schema_path=SCHEMA_PATH) as store:
        target = store.upsert_source_player("liquipedia", {
            "external_id": "tired73", "nickname": "tired73", "full_name": "Reviewed Person",
            "platform_ids": {"steam": steam, "faceit": bad},
        })
        run_sync(store, pandascore_client=OtherPlayer(), include_majors=False,
                 reviewed_player_overrides=[review])
        other = store.resolve_player_id("pandascore", "swirn")
        assert target != other
        assert store.resolve_player_id("faceit", bad) == other
        assert store.resolve_player_id("faceit", good) == target
        assert store.audit(target)["player"]["full_name"] == "Reviewed Person"


def test_numbered_major_team_aliases_do_not_replace_existing_team_names(tmp_path):
    from cs_guess_scraper.liquipedia import parse_major_player_database

    rows = parse_major_player_database("""
    {{MajorsPlayerDBTable
     |p1=Example
     |p1event1=[[Example/2026/First|First Major]]
     |p1event1team=fixture club
     |p1event1date=2026-01-01
     |p1event1filtercategories=cs2
     |p1event2=[[Example/2026/Second|Second Major]]
     |p1event2team=new club
     |p1event2date=2026-05-01
     |p1event2filtercategories=cs2
    }}
    """)
    events, rejected = group_liquipedia_major_records(rows)
    assert rejected == 0
    with PlayerStore(tmp_path / "players.sqlite3", schema_path=SCHEMA_PATH) as store:
        store.upsert_source_player("liquipedia", {
            "external_id": "Example",
            "nickname": "Example",
            "current_team": {"external_id": "Fixture_Club", "name": "Fixture Club"},
        }, {"fetched_at": "2026-07-01T00:00:00Z"})

        result = store.upsert_major_records(
            "liquipedia", events, {"fetched_at": "2026-07-02T00:00:00Z"}
        )
        store.merge_all()
        assert result["appearances"] == 2
        fixtures = store.connection.execute(
            "SELECT team_id FROM team_source_ids WHERE external_id IN "
            "('Fixture_Club', 'fixture club')"
        ).fetchall()
        assert len(fixtures) == 2
        assert len({row["team_id"] for row in fixtures}) == 1
        names = store.connection.execute(
            "SELECT canonical_name FROM teams ORDER BY canonical_name"
        ).fetchall()
        assert [row["canonical_name"] for row in names] == ["Fixture Club", "new club"]

        store.upsert_source_player("liquipedia", {
            "external_id": "Example",
            "nickname": "Example",
            "current_team": {"external_id": "new club", "name": "New Club Esports"},
        }, {"fetched_at": "2026-07-03T00:00:00Z"})
        store.merge_all()
        assert store.connection.execute(
            "SELECT canonical_name FROM teams WHERE canonical_name = 'New Club Esports'"
        ).fetchone() is not None
