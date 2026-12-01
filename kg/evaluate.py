"""Measure the model instead of guessing: the same inputs, scored the same way, every run.

  .venv/bin/python -m kg.evaluate extraction   # 5 datasheets against data/datasheets/gold.json
  .venv/bin/python -m kg.evaluate questions    # 10 questions against answers computed with Cypher
  .venv/bin/python -m kg.evaluate questions --limit 3

Both print a score table and save it under eval/results/, so two models or two
versions of a prompt can be compared.

The runs go through Langfuse's experiment runner. With LANGFUSE keys in .env each
run also shows up in Langfuse with its traces and scores. Without keys it runs
locally and nothing is sent anywhere.

The scoring itself is plain code (no model judges a model):
  extraction  compare with a hand-written answer key, material by material
  questions   run a hand-written Cypher query for the true answer, then check
              that the reply contains it and names nothing it should not
"""
import asyncio
import json
import os
import re
import sys
import time
from datetime import date
from pathlib import Path
from statistics import mean

from kg.extract import Plan, extractor, make_plan, read_sheet, settings
from kg.query import table

ROOT = Path(__file__).resolve().parent.parent
SHEETS = ROOT / "data" / "datasheets"
QUESTIONS = ROOT / "eval" / "questions.json"
RESULTS = ROOT / "eval" / "results"

EXTRACTION_METRICS = ["fields", "precision", "recall", "f1", "mass", "hazard"]


# ---------- scoring: datasheet extraction ----------

def simplify(name: str) -> str:
    """Lower case, with everything except letters and digits turned into spaces."""
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


def same_name(a: str, b: str) -> bool:
    """True if one name contains the other, ignoring case and punctuation."""
    a = simplify(a)
    b = simplify(b)
    if a == "" or b == "":
        return False
    return a in b or b in a


def plan_output(plan: Plan) -> dict:
    materials = []
    for line in plan.lines:
        materials.append({"name": line.name, "cas": line.cas, "mass_g": line.mass_g,
                          "hazard": line.hazard_note is not None})
    return {"component_name": plan.name, "component_type": plan.component_type,
            "manufacturer": plan.manufacturer, "recyclable": plan.recyclable,
            "materials": materials, "problems": plan.problems}


def score_extraction(output: dict, gold: dict) -> dict[str, float]:
    """Compare one extracted datasheet with its answer key. Every score is 0..1.

    fields     share of the four component fields that are right
    precision  share of the extracted materials that are really in the sheet
    recall     share of the sheet's materials that were extracted
    f1         the two combined
    mass       share of the matched materials whose grams are right (within 2 %)
    hazard     share of the matched materials with the right hazard flag
    """
    if "error" in output:
        return dict.fromkeys(EXTRACTION_METRICS, 0.0)

    fields = mean([same_name(output["component_name"], gold["component_name"]),
                   output["component_type"] == gold["component_type"],
                   same_name(output["manufacturer"], gold["manufacturer"]),
                   output["recyclable"] == gold["recyclable"]])

    # A material is identified by its CAS number, or by its name if it has none.
    def key(m: dict) -> str:
        return m["cas"] or m["name"].lower()

    want = {}                                 # what the answer key says
    for m in gold["materials"]:
        want[key(m)] = m
    got = {}                                  # what the model found
    for m in output["materials"]:
        got[key(m)] = m
    hit = want.keys() & got.keys()            # the materials that are in both

    precision = 0.0
    if got:
        precision = len(hit) / len(got)
    recall = len(hit) / len(want)
    f1 = 0.0
    if hit:
        f1 = 2 * precision * recall / (precision + recall)

    # For the materials found in both: is the mass within 2 %, and is the hazard flag right?
    mass_ok = 0
    hazard_ok = 0
    for k in hit:
        allowed = max(0.02 * want[k]["mass_g"], 0.001)
        if abs(got[k]["mass_g"] - want[k]["mass_g"]) <= allowed:
            mass_ok += 1
        if got[k]["hazard"] == (k in gold["hazardous"]):
            hazard_ok += 1
    mass = 0.0
    hazard = 0.0
    if hit:
        mass = mass_ok / len(hit)
        hazard = hazard_ok / len(hit)
    return {"fields": fields, "precision": precision, "recall": recall,
            "f1": f1, "mass": mass, "hazard": hazard}


# ---------- scoring: questions ----------

NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def score_answer(answer: str, expected: list, universe: list[str]) -> tuple[bool, str]:
    """Is the reply right? It must contain every expected value, and it must not
    name any other candidate (universe: all names of that kind, e.g. all products)."""
    text = answer.lower()
    numbers = []
    for found_text in NUMBER.findall(answer):
        numbers.append(float(found_text.replace(",", "")))      # "1,250.5" -> 1250.5

    # Which names does the reply mention? Longest first, and each match is removed,
    # so "Pulse 6" is not found inside "Pulse 6 Lite".
    names = set(universe)
    for v in expected:
        if isinstance(v, str):
            names.add(v)
    mentioned = set()
    for name in sorted(names, key=len, reverse=True):
        if name.lower() in text:
            mentioned.add(name)
            text = text.replace(name.lower(), " ")

    # Every expected value must appear: a number (to within 0.005) or a name.
    missing = []
    for v in expected:
        if isinstance(v, (int, float)):
            found = False
            for n in numbers:
                if abs(n - v) < 0.005:
                    found = True
            if not found:
                missing.append(str(v))
        elif v not in mentioned:
            missing.append(str(v))

    # No other candidate may be named.
    extra = []
    for name in universe:
        if name in mentioned and name not in expected:
            extra.append(name)

    parts = []
    if missing:
        parts.append(f"missing: {', '.join(missing)}")
    if extra:
        parts.append(f"wrong extra: {', '.join(extra)}")
    return not missing and not extra, "; ".join(parts)


def true_answers(questions: list[dict]) -> list[dict]:
    """Run each question's Cypher to get the answer the reply is checked against."""
    from kg.to_neo4j import driver

    def values(db, cypher: str) -> list:
        result = []
        for record in db.execute_query(cypher).records:
            for v in record.values():
                result.append(v)
        return result

    answers = []
    with driver() as db:
        for q in questions:
            expected = values(db, q["cypher"])
            universe = []
            if "universe" in q:
                universe = values(db, q["universe"])
            answers.append({"input": q["question"],
                            "expected_output": {"values": expected, "universe": universe}})
    return answers


# ---------- the two experiments ----------

async def patiently(call, waits: int = 5):
    """Run a model call; when the provider says 'rate limit', wait a minute and try again."""
    from pydantic_ai.exceptions import ModelHTTPError
    for attempt in range(waits + 1):
        start = time.time()
        try:
            return await call(), round(time.time() - start)
        except ModelHTTPError as e:
            if e.status_code != 429 or attempt == waits:
                raise
            await asyncio.sleep(62)


def run_extraction(model: str, limit: int | None) -> tuple[list[str], list[list], dict]:
    from langfuse import Evaluation, get_client

    gold = json.loads((SHEETS / "gold.json").read_text())
    data = []
    for name, answer in list(gold.items())[:limit]:
        data.append({"input": {"file": name, "text": read_sheet(SHEETS / name)},
                     "expected_output": answer})

    async def task(*, item, **_):
        start = time.time()
        try:
            result = await extractor.run(item["input"]["text"], model=model,
                                         model_settings=settings(model))
            plan = make_plan(result.output)
            output = plan_output(plan)
        except Exception as e:          # the model gave up, or the server is down
            output = {"error": f"{type(e).__name__}: {e}"}
        output["seconds"] = round(time.time() - start)
        return output

    def evaluator(*, output, expected_output, **_):
        evaluations = []
        for metric, score in score_extraction(output, expected_output).items():
            evaluations.append(Evaluation(name=metric, value=score))
        return evaluations

    result = get_client().run_experiment(name="datasheet-extraction", run_name=f"{model} {date.today()}",
                                         data=data, task=task, evaluators=[evaluator], max_concurrency=1)
    rows = []                                 # for the printed table
    items = []                                # for the saved JSON file
    for r in result.item_results:
        scores = {}
        for evaluation in r.evaluations:
            scores[evaluation.name] = evaluation.value

        note = r.output.get("error")
        if not note:
            note = "; ".join(r.output["problems"])

        file = r.item["input"]["file"]
        row = [file]
        for metric in EXTRACTION_METRICS:
            row.append(f"{scores[metric]:.2f}")
        row.append(f"{r.output['seconds']}s")
        row.append(note[:60])
        rows.append(row)
        items.append({"file": file, "scores": scores, "output": r.output})

    # The last row: the mean of each metric over all datasheets.
    summary = {}
    mean_row = ["MEAN"]
    for metric in EXTRACTION_METRICS:
        values = []
        for item in items:
            values.append(item["scores"][metric])
        summary[metric] = round(mean(values), 3)
        mean_row.append(f"{summary[metric]:.2f}")
    rows.append(mean_row + ["", ""])
    return ["datasheet", *EXTRACTION_METRICS, "time", "note"], rows, {"summary": summary, "items": items}


def run_questions(model: str, limit: int | None) -> tuple[list[str], list[list], dict]:
    from langfuse import Evaluation, get_client
    from kg.agent import Deps, agent, run_settings

    data = true_answers(json.loads(QUESTIONS.read_text())[:limit])

    def always_no(summary: str) -> bool:
        return False                          # an evaluation must never change the data

    async def task(*, item, **_):
        async def ask():
            return await agent.run(item["input"], model=model, deps=Deps(confirm=always_no),
                                   model_settings=run_settings())
        try:
            result, seconds = await patiently(ask)
            return {"answer": result.output, "seconds": seconds}
        except Exception as e:
            return {"answer": f"ERROR: {type(e).__name__}: {e}", "seconds": 0}

    def evaluator(*, output, expected_output, **_):
        correct, comment = score_answer(output["answer"], expected_output["values"], expected_output["universe"])
        return Evaluation(name="correct", value=float(correct), comment=comment)

    result = get_client().run_experiment(name="shop-questions", run_name=f"{model} {date.today()}",
                                         data=data, task=task, evaluators=[evaluator], max_concurrency=1)
    rows = []                                 # for the printed table
    items = []                                # for the saved JSON file
    right = 0
    for n, r in enumerate(result.item_results, start=1):
        verdict = r.evaluations[0]
        comment = verdict.comment or ""
        if verdict.value:
            right += 1
            correct_text = "yes"
        else:
            correct_text = "NO"
        rows.append([str(n), r.item["input"][:58], correct_text,
                     f"{r.output['seconds']}s", comment[:50]])
        items.append({"question": r.item["input"], "expected": r.item["expected_output"]["values"],
                      "correct": bool(verdict.value), "comment": verdict.comment, **r.output})
    rows.append(["", "TOTAL", f"{right}/{len(items)}", "", ""])
    cols = ["#", "question", "correct", "time", "why not"]
    details = {"summary": {"correct": right, "of": len(items)}, "items": items}
    return cols, rows, details


def main() -> None:
    from dotenv import load_dotenv
    from kg.agent import DEFAULT_MODEL
    from kg.tracing import flush, setup_tracing
    load_dotenv()
    os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
    os.environ.setdefault("OLLAMA_BASE_URL", "http://localhost:11434/v1")
    model = os.environ.get("ESHOP_MODEL", DEFAULT_MODEL)

    args = sys.argv[1:]
    kind = ""
    if args:
        kind = args[0]
    if kind not in ("extraction", "questions"):
        sys.exit("Usage: python -m kg.evaluate extraction|questions [--limit N]")
    limit = None
    if "--limit" in args:
        position = args.index("--limit")
        limit = int(args[position + 1])       # the number after --limit

    tracing = setup_tracing()
    if not tracing:      # without keys the Langfuse client only complains that it is off
        import logging
        logging.getLogger("langfuse").setLevel(logging.CRITICAL)
    thinking = kind == "questions" or "extra_body" not in settings(model)
    print(f"Evaluating {kind} with {model} (thinking {'on' if thinking else 'off'}, "
          f"Langfuse {'on' if tracing else 'off'}) ...")
    if kind == "extraction":
        cols, rows, details = run_extraction(model, limit)
    else:
        cols, rows, details = run_questions(model, limit)
    print()
    table(cols, rows)

    RESULTS.mkdir(parents=True, exist_ok=True)
    safe_model = re.sub(r"[^A-Za-z0-9.-]+", "_", model)     # a model name may contain / or :
    file_name = f"{kind}__{safe_model}"
    if thinking and kind == "extraction":
        file_name += "__thinking"
    out = RESULTS / f"{file_name}.json"
    out.write_text(json.dumps({"kind": kind, "model": model, "thinking": thinking,
                               "date": str(date.today()), **details},
                              indent=2, ensure_ascii=False) + "\n")
    print(f"\nSaved to {out.relative_to(ROOT)}")
    flush()


if __name__ == "__main__":
    main()
