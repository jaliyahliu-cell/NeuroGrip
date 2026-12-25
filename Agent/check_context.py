"""Offline Agent contract checks. No external model calls."""
import json,unittest
from types import SimpleNamespace
from unittest.mock import Mock,patch
import agent_api as api
from decision.model_choice import select_choice
from decision.plan_generator import Choice


class Context(unittest.TestCase):
    def test_memory_and_consent(self):
        msg=api.Message(session_id="a"*32,language="en",channel="text",patient_text="Current question",
                        processing_consent=True,history=[dict(user="older",assistant="answer")])
        with patch.object(api,"extract",side_effect=RuntimeError) as extract:
            api.respond(api.Thread(0),msg,False)
            extract.assert_not_called()
            msg.external_consent=True
            with self.assertRaises(RuntimeError):
                api.respond(api.Thread(0),msg,False)
            data=json.loads(extract.call_args.args[1])
            self.assertEqual(data["current_message"],"Current question")
            self.assertEqual(data["previous_dialog"][0]["user"],"older")

    def test_selected_summary(self):
        intent=SimpleNamespace(options=["hold"],task="demo",reported=[],advised=[])
        model=Mock()
        model.invoke.return_value.content='{"focus":"hold","activity":"timeline"}'
        for summary in (None,"Time in target 75%"):
            choice,reason=select_choice(model,intent,[],None,Choice,summary)
            self.assertIsNone(reason)
            payload=json.loads(model.invoke.call_args.args[0][-1].content)
            self.assertEqual(payload.get("practice_summary"),summary)
            self.assertEqual("practice_summary" in payload,bool(summary))


if __name__=="__main__":
    unittest.main()

