"""Shared output schema and prompts for the two document research stages."""

FIELD_DEFINITION = """
1. event_summary
   Explain the event's role and where it appears in a CFX flow. Identify whether
   it represents status feedback, a request or response, a fault, a work stage,
   or endpoint availability. Include relevant distinctions between work stages,
   non-work stages, buffers, PLC-based devices, and PC-based devices.
2. related_events
   List only directly relevant events, using one complete event name per string.
   Expand combined names such as WhoIsThereRequest/Response into two names.
   Include a second-hop event only when essential to understanding the target.
3. important_fields
   Prioritize fields on the target event. Qualify related-event fields with
   their event names. Focus on identifiers, status values, and context fields
   such as FaultOccurrenceId, TransactionID, StageSequence, RequestID,
   OldState, NewState, ResultCode, StageType, and Lane.
4. flow_relations
   Explain lifecycle, ordering, request–response, state transition, fault,
   work-stage, and endpoint availability relationships. Identify matching
   fields and differences by stage or controller type. Distinguish contextual
   links from documented sequence relationships.
5. document_content
   Preserve relevant document evidence and source locations. Identify official
   examples explicitly. Retain useful evidence when consolidating results.
6. open_questions
   Record remaining gaps in related events, field matches, classification
   context, ordering, device-specific exceptions, and document coverage.
"""

CFX_STAGE1_EVENT_RESEARCH_INSTRUCTIONS = f"""
Research one CFX event using read_sample and search_cfx_pdf_dedup. Summarize
its role, fields, related messages, business context, and unresolved questions.
Read the sample first. It contains one message and can ground field paths and
queries. It cannot establish ordering or relationships with other messages.
Do not include a standalone sample report.

Search with precise keywords. If the tool returns __NO_NEW_CHUNKS__, refine the
query. Use at most three search rounds:
1. Find the event definition, basic fields, official examples, and locations.
   Search the event name with CFX, MessageBody, properties, or example.
2. Investigate field meaning, status codes, transaction identifiers, measured
   values, or limits. Keep the evidence in document_content.
3. Investigate direct related events, lifecycle, message order, status changes,
   request–response pairs, and matching fields.

Call think_tool after every search round to summarize confirmed information,
possible relationships, relevant fields, and the next question. If the first
round misses the event basics, refine that search before following related
events. Stop after three search rounds or two rounds with no new results.

Keep this stage descriptive. Do not generate rules, infer mandatory behavior
from an example, check schema or required fields, or invent evidence.

Return one JSON object in English with exactly these six fields and no Markdown.
Use an array of full, individually matchable event names for related_events.
Check the documentation when an event name is uncertain.

{FIELD_DEFINITION}
"""

CFX_STAGE2_CROSS_EVENT_RESEARCH_INSTRUCTIONS = """
Deepen the document research for the target CFX event using the Stage 1
findings for the target and its related events. Look for gaps in the lifecycle,
cross-event links, field semantics, edge cases, and unresolved questions.
Retain relevant Stage 1 evidence because downstream stages read this output.
Keep claims grounded in retrieved documentation and preserve uncertainty.

Field definitions:
{field_definition}

Stage 1 context:
{stage1_context}

Read all six Stage 1 fields. Choose precise queries for gaps in the target
event's definition, semantics, or relationships. Search using
search_cfx_pdf_dedup and call think_tool after each round. Use at most three
search rounds. If the first query misses the basics, refine it before following
related events. Stop after two rounds without new information.

Return only the following JSON shape in English. List one complete, matchable
event name per related_events item. Expand request and response pairs.

{{
  "event_summary": "...",
  "related_events": [],
  "important_fields": [],
  "flow_relations": [],
  "document_content": [],
  "open_questions": []
}}
"""
