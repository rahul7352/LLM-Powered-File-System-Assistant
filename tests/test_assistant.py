"""Tests the tool-calling loop with a fake OpenAI client (no network needed)."""
import json
from types import SimpleNamespace as NS

import fs_tools
import llm_file_assistant as asst


def tool_call(name, args, id="call_1"):
    return NS(id=id, function=NS(name=name, arguments=json.dumps(args)))


class FakeClient:
    def __init__(self, scripted):
        self.scripted = list(scripted)
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **kwargs):
        msg = self.scripted.pop(0)
        return NS(choices=[NS(message=msg)])


def test_execute_tool_unknown_and_bad_args():
    assert "Unknown tool" in asst.execute_tool("nope", "{}")
    assert "Invalid JSON" in asst.execute_tool("read_file", "{bad")
    assert "Bad arguments" in asst.execute_tool("read_file", "{}")


def test_loop_runs_tool_then_answers(tmp_path):
    fs_tools.set_base_dir(tmp_path)
    client = FakeClient([
        NS(content=None, tool_calls=[tool_call("write_file", {"filepath": "s/x.txt", "content": "hi"})]),
        NS(content="Done, wrote s/x.txt", tool_calls=None),
    ])
    answer = asst.run_assistant("write a file", client=client, verbose=False)
    assert answer == "Done, wrote s/x.txt"
    assert (tmp_path / "s/x.txt").read_text() == "hi"


def test_loop_stops_after_max_iterations(tmp_path):
    fs_tools.set_base_dir(tmp_path)
    looping = [NS(content=None, tool_calls=[tool_call("list_files", {"directory": "."})])] * asst.MAX_ITERATIONS
    answer = asst.run_assistant("loop", client=FakeClient(looping), verbose=False)
    assert "maximum" in answer


def test_api_error_is_reported():
    class Boom:
        chat = NS(completions=NS(create=lambda **k: (_ for _ in ()).throw(RuntimeError("down"))))
    assert "Error calling" in asst.run_assistant("hi", client=Boom(), verbose=False)


def test_large_tool_result_is_truncated_as_valid_json(tmp_path):
    fs_tools.set_base_dir(tmp_path)
    (tmp_path / "big.txt").write_text("word " * 20000)
    out = json.loads(asst.execute_tool("read_file", json.dumps({"filepath": "big.txt"})))
    assert out["truncated"] is True


def test_llm_write_does_not_overwrite_by_default(tmp_path):
    fs_tools.set_base_dir(tmp_path)
    (tmp_path / "s.txt").write_text("keep me")
    out = json.loads(asst.execute_tool("write_file", json.dumps({"filepath": "s.txt", "content": "x"})))
    assert out["success"] is False and out["already_exists"] is True
    assert (tmp_path / "s.txt").read_text() == "keep me"


def test_llm_can_overwrite_when_explicit(tmp_path):
    fs_tools.set_base_dir(tmp_path)
    (tmp_path / "s.txt").write_text("old")
    args = json.dumps({"filepath": "s.txt", "content": "new", "overwrite": True})
    assert json.loads(asst.execute_tool("write_file", args))["success"] is True
    assert (tmp_path / "s.txt").read_text() == "new"
