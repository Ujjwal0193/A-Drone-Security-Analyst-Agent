"""LLM fallback for descriptions the regex parser can't read (sim/text_parser.py)."""

from agent import loop
from agent.prompts import PARSER_SYSTEM, ParsedObjects, parser_request
from agent.providers import Chain
from sim.text_parser import _QUOTED, Fallback, ParsedObject


def llm_parser(chain: Chain) -> Fallback:
    def parse(desc: str) -> list[ParsedObject]:
        text = _QUOTED.sub(" ", desc)  # sign and note text never reaches the model
        outcome = loop.run(chain, PARSER_SYSTEM, parser_request(text), ParsedObjects)
        return [ParsedObject(**item.model_dump()) for item in outcome.value.objects]

    return parse
