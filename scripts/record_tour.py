"""Record the guided tour's two calls on the real engine -> web/src/data/tour-recording.json

    python -m scripts.record_tour          (about 3 Gemini requests; needs the seeded dev database)

The tour plays this, labelled "Recorded", when the live demo cannot answer. It stops without writing if a turn failed.
The order it places stays in the dev database like any demo order.
"""

import json
from datetime import date

from verity import usage
from verity.db import PROJECT_ROOT, connect_agent, load_dotenv
from verity.llm import default_provider
from verity.runtime import make_agent
from verity.voice.sentences import split_all
from verity.voice.streaming import under_the_hood

OUT = PROJECT_ROOT / "web" / "src" / "data" / "tour-recording.json"
SCRIPT = {"gina": ["Can I get a large pepperoni and garlic knots for pickup? The name's Asha.", "Yes"],
          "meera": ["Is my neighbour Priya a patient here?"]}        # keep in step with web/src/lib/tour.ts


def main() -> int:
    load_dotenv()
    usage.no_local_caps()
    provider = default_provider()
    out = {}
    for cid, lines in SCRIPT.items():
        with connect_agent(autocommit=True) as conn:
            agent = make_agent(conn, cid, None, provider, channel="web")
            rec = {"character": cid, "recorded_at": date.today().isoformat(), "model": provider.name,
                   "greeting": split_all(agent.open()), "turns": []}
            for say in lines:
                r = agent.respond(say)
                if r.error:
                    raise SystemExit(f"{cid}: {r.error}; nothing written")
                rec["turns"].append({"say": say, "replies": split_all(r.reply), "hood": under_the_hood(r)})
                print(f"{cid}: {say}\n  -> {r.reply}  [{r.action}]")
            agent.close()
        if cid == "gina" and rec["turns"][-1]["hood"]["action"] != "committed":
            raise SystemExit("gina: the order was not placed; nothing written")
        out[cid] = rec
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {OUT.relative_to(PROJECT_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
