"""Role-specific follow-ups inferred from the local RDFS domain vocabulary."""
from pathlib import Path
import json
import re

from rdflib import Graph, Namespace, RDF, RDFS

D = Namespace("urn:dajian:")
GRAPH = Graph().parse(Path(__file__).with_name("domain.ttl"), format="turtle")


def concepts():
    for topic in set(GRAPH.subjects(RDFS.subClassOf)):
        parents = set(GRAPH.transitive_objects(topic, RDFS.subClassOf))
        if D.Topic not in parents:
            continue
        for label in GRAPH.objects(topic, RDFS.label):
            yield str(label), parents


TOPICS = sorted(concepts(), key=lambda pair: (-len(pair[1]), -len(pair[0]), pair[0]))
STAGES = {"experience_followup", "situational_questions", "questioning"}


def infer(context):
    """Missing mentions suggest a question, never a negative assessment."""
    if context["stage"] not in STAGES:
        return None
    role = D[context["subagent"].id]
    allowed = set(GRAPH.objects(role, D.examines))
    answers = [m["content"] for m in context["messages"] if m["role"] == "user"]
    history = "\n".join(answers).casefold()
    asked = [m["content"] for m in context["messages"] if m["role"] == "assistant"]
    docs = [m.get("parsedContent") or {} for m in context.get("materials", [])]
    docs.append((context.get("resume") or {}).get("parsedContent") or {})
    facts = [{k:v for k,v in doc.items() if k not in ("warnings","evidence","possibleQuestions")} for doc in docs]
    sources = [("回答", answers[-1] if answers else ""),
               ("材料", json.dumps(facts, ensure_ascii=False)), ("历史回答", history)]
    for source, text in sources:
        for label, parents in TOPICS:
            if not re.search(re.escape(label) if not label.isascii() else
                             r"(?<![a-z0-9_])" + re.escape(label) + r"(?![a-z0-9_])", text, re.I):
                continue
            for parent in sorted(parents):
                for goal in sorted(allowed.intersection(GRAPH.objects(parent, D.requires))):
                    if (goal, RDF.type, D.Evidence) not in GRAPH:
                        continue
                    if any(str(m).casefold() in history for m in GRAPH.objects(goal, D.marker)):
                        continue
                    question = str(GRAPH.value(goal, D.ask))
                    if any(question in msg for msg in asked):
                        continue
                    return dict(topic=label, concept=str(GRAPH.value(parent, RDFS.label)),
                                focus=str(GRAPH.value(goal, RDFS.label)), source=source,
                                question=question)
    return None
