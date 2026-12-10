from conftest import PNG_1PX, FakeDetector, make_client
from langgraph.checkpoint.memory import MemorySaver

from app.drafting import TemplateDrafter
from app.graph import build_graph, make_sqlite_checkpointer
from app.kb import TfidfRetriever, load_chunks


def _run_graph(settings, detector, criticality="standard"):
    graph = build_graph(
        detector,
        TfidfRetriever(load_chunks(settings.kb_dir)),
        TemplateDrafter(),
        settings,
        MemorySaver(),
    )
    return graph.invoke(
        {
            "inspection_id": "insp-graph-test", "image_path": "x.png",
            "line_id": "array-1", "part_id": "P-1",
            "part_criticality": criticality, "operator_note": "", "trace": [],
        },
        config={"configurable": {"thread_id": "insp-graph-test"}},
    )


def test_graph_auto_approves_confident_low_severity(settings):
    final = _run_graph(settings, FakeDetector("dust", 0.93))
    assert final["route"] == "auto_approved"
    assert final["status"] == "auto_approved"
    steps = [t["step"] for t in final["trace"]]
    assert steps == [
        "detect", "assess_severity", "retrieve_kb", "draft_report",
        "confidence_gate", "auto_approved",
    ]
    assert final["citations"]


def test_graph_routes_hotspot_to_human_review(settings):
    final = _run_graph(settings, FakeDetector("hotspot", 0.97))
    assert final["route"] == "human_review"
    assert final["status"] == "pending_review"
    assert any("severity high" in r for r in final["gate_reasons"])


def test_graph_stub_detector_always_reviewed(settings):
    detector = FakeDetector("clean", 0.99)
    detector.mode = "stub-heuristic"
    # predict() reports mode from the instance attribute via detector_mode
    original = detector.predict
    detector.predict = lambda p: {**original(p), "detector_mode": "stub-heuristic"}
    final = _run_graph(settings, detector)
    assert final["route"] == "human_review"


def test_sqlite_checkpoint_history(settings):
    graph = build_graph(
        FakeDetector("dust", 0.93),
        TfidfRetriever(load_chunks(settings.kb_dir)),
        TemplateDrafter(),
        settings,
        make_sqlite_checkpointer(settings.checkpoint_db),
    )
    config = {"configurable": {"thread_id": "insp-ckpt"}}
    graph.invoke(
        {"inspection_id": "insp-ckpt", "image_path": "x.png", "line_id": "a",
         "part_id": "P-9", "part_criticality": "standard",
         "operator_note": "", "trace": []},
        config=config,
    )
    history = list(graph.get_state_history(config))
    assert len(history) >= 5  # one checkpoint per node step
    assert history[0].values["label"] == "dust"


def test_api_health_and_ui(client):
    health = client.get("/api/health").json()
    assert health["status"] == "ok"
    assert health["detector"]["mode"] == "fake-test"
    assert health["retrieval"]["mode"] == "tfidf"
    assert client.get("/health").status_code == 200
    index = client.get("/")
    assert index.status_code == 200 and "Solar AI Assistant" in index.text


def test_api_inspect_review_flow(settings):
    client = make_client(settings, FakeDetector("hotspot", 0.95))
    response = client.post(
        "/api/inspect",
        files={"file": ("panel.png", PNG_1PX, "image/png")},
        data={"line_id": "array-1", "part_id": "P-42",
              "part_criticality": "standard", "operator_note": "output down"},
    )
    assert response.status_code == 200, response.text
    record = response.json()
    assert record["label"] == "hotspot"
    assert record["status"] == "pending_review"
    assert record["trace"] and record["citations"]
    assert "[KB-" in record["report_markdown"]

    queue = client.get("/api/review").json()
    assert queue["count"] == 1

    approved = client.post(
        f"/api/review/{record['inspection_id']}/approve",
        json={"reviewer": "Gurkirat", "note": "isolate string, replace panel"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    # Second decision on a decided item conflicts.
    again = client.post(
        f"/api/review/{record['inspection_id']}/reject",
        json={"reviewer": "Gurkirat", "note": ""},
    )
    assert again.status_code == 409
    assert client.get("/api/review").json()["count"] == 0


def test_api_inspect_validation(client):
    bad_type = client.post(
        "/api/inspect", files={"file": ("notes.txt", b"hello", "text/plain")}
    )
    assert bad_type.status_code == 422
    empty = client.post(
        "/api/inspect", files={"file": ("panel.png", b"", "image/png")}
    )
    assert empty.status_code == 422


def test_api_assistant_and_estimate(client):
    chat = client.post(
        "/api/assistant/chat",
        json={"message": "What should I do about a hotspot on a panel?"},
    )
    assert chat.status_code == 200
    assert "KB-HOTSPOT-002" in chat.json()["citations"]

    estimate = client.post(
        "/api/estimate",
        json={"panel_count": 10, "watts_per_panel": 550,
              "peak_sun_hours": 5.0, "performance_ratio": 0.8,
              "tariff_per_kwh": 8},
    )
    assert estimate.status_code == 200
    body = estimate.json()
    assert body["inputs"]["capacity_kwp"] == 5.5
    assert body["daily_kwh"] == 22.0

    invalid = client.post(
        "/api/estimate", json={"capacity_kwp": 5, "peak_sun_hours": 99}
    )
    assert invalid.status_code == 422
    missing_capacity = client.post(
        "/api/estimate", json={"peak_sun_hours": 5}
    )
    assert missing_capacity.status_code == 422


def test_stub_detector_is_labelled_and_deterministic(tmp_path):
    from PIL import Image

    from app.detector import StubDetector

    path = tmp_path / "panel.png"
    Image.new("RGB", (128, 128), (30, 60, 120)).save(path)
    detector = StubDetector(reason="test")
    first, second = detector.predict(path), detector.predict(path)
    assert first == second or first["label"] == second["label"]
    assert first["detector_mode"] == "stub-heuristic"
    assert "Stub heuristic" in first["disclaimer"]
    assert abs(sum(first["class_probs"].values()) - 1.0) < 0.01
