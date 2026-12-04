from agents import nodes
from agents.state import CandidatePatch, LocalizationPlan


class FakeBatchLLM:
    def __init__(self, outputs):
        self.outputs = outputs
        self.inputs = None
        self.config = None

    def batch(self, inputs, config=None):
        self.inputs = inputs
        self.config = config
        return self.outputs


def test_candidate_generation_batches_independent_strategies(monkeypatch):
    candidates = [
        CandidatePatch(strategy_name="unlabeled A", explanation="small fix", edits=[]),
        CandidatePatch(strategy_name="unlabeled B", explanation="defensive fix", edits=[]),
    ]
    llm = FakeBatchLLM(candidates)
    monkeypatch.setattr(nodes, "get_structured_llm", lambda *args, **kwargs: llm)
    state = {
        "iteration": 0,
        "execution_logs": [],
        "localization": LocalizationPlan(
            target_files=["inventory.py"],
            target_symbols=["reserve_stock"],
            root_cause_hypothesis="quantity validation is missing",
        ),
        "issue_description": "Reject invalid stock reservations",
        "blast_radius_context": "process_order calls reserve_stock",
        "file_contents_context": "def reserve_stock(): pass",
        "last_error_trace": "",
    }

    result = nodes.generate_candidates_node(state)

    assert llm.config == {"max_concurrency": 2}
    assert len(llm.inputs) == 2
    assert result["candidate_a"].strategy_name == "Candidate A (Surgical Minimalist)"
    assert result["candidate_b"].strategy_name == "Candidate B (Defensive Root-Cause)"
    assert any("model calls (parallel)" in log for log in result["execution_logs"])
