from typing import Type, Any, Dict, List, Optional
from pydantic import BaseModel, Field
from langchain_core.output_parsers import PydanticOutputParser
from langchain_core.prompts import PromptTemplate
from langchain_core.messages import BaseMessage
import json
import re
from dataclasses import dataclass
from cfx_examiner.utils.llm_util import llm


@dataclass
class ParseResult:
    """Result of parsing a model response."""

    success: bool
    data: Any
    raw_content: str
    error: Optional[str] = None


def generate_with_structured_output(
    prompt: str,
    output_model: Type[BaseModel],
    example_output: Optional[str] = None,
    max_retries: int = 2,
) -> ParseResult:

    parser = PydanticOutputParser(pydantic_object=output_model)
    example = example_output or get_default_example(output_model)

    full_prompt = f"""
{prompt}

{parser.get_format_instructions()}

Example output:
{example}
""".strip()

    last_error = None

    for attempt in range(max_retries + 1):
        try:
            resp = llm.invoke(full_prompt)
            raw_content = resp.content if hasattr(resp, "content") else str(resp)

            # Parse JSON before validating the payload.
            data = None
            try:
                data = json.loads(raw_content)
            except Exception:
                # Try to extract a JSON object.
                obj_match = re.search(r"\{.*\}", raw_content, re.DOTALL)
                if obj_match:
                    try:
                        data = json.loads(obj_match.group())
                    except Exception:
                        pass

                # Try to extract a JSON array.
                if data is None:
                    arr_match = re.search(r"\[.*\]", raw_content, re.DOTALL)
                    if arr_match:
                        try:
                            data = json.loads(arr_match.group())
                        except Exception:
                            pass

            if data is None:
                last_error = "JSON parse failed"
                continue

            # Validate the parsed object or array.
            try:
                # A single result.
                if isinstance(data, dict):
                    validated = output_model.model_validate(data)
                    return ParseResult(
                        success=True, data=validated, raw_content=raw_content
                    )

                # Multiple results.
                if isinstance(data, list):
                    validated_list = []
                    for item in data:
                        validated_list.append(output_model.model_validate(item))
                    return ParseResult(
                        success=True, data=validated_list, raw_content=raw_content
                    )

                last_error = "Expected a JSON object or array"

            except Exception as e:
                last_error = f"Pydantic validation failed: {e}"

        except Exception as e:
            last_error = str(e)

    return ParseResult(
        success=False,
        data=None,
        raw_content=raw_content if "raw_content" in locals() else "",
        error=f"Structured output parsing failed: {last_error}",
    )


def parse_json_fallback(content: str, output_model: Type[BaseModel]) -> ParseResult:
    """Extract a JSON block and validate it against the Pydantic schema."""

    # Extract JSON from a fenced block or inline text.
    json_match = re.search(r"\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}", content, re.DOTALL)
    if not json_match:
        return ParseResult(
            success=False, data=None, raw_content=content, error="No JSON found"
        )

    json_str = json_match.group()

    try:
        # Parse the extracted JSON.
        data = json.loads(json_str)

        # Validate with Pydantic's coercion rules.
        validated_data = output_model.model_validate(data)
        return ParseResult(success=True, data=validated_data, raw_content=content)

    except json.JSONDecodeError:
        return ParseResult(
            success=False, data=None, raw_content=content, error="Invalid JSON syntax"
        )
    except Exception as e:
        return ParseResult(
            success=False,
            data=None,
            raw_content=content,
            error=f"Pydantic validation failed: {str(e)}",
        )


def get_default_example(model_cls: Type[BaseModel]) -> str:
    """Build an illustrative JSON response from the output schema."""
    example_data = {}
    for field_name, field_info in model_cls.model_fields.items():
        field_type = field_info.annotation

        # Generate sample values based on the field type.
        if field_type == str:
            example_data[field_name] = f"example_{field_name}"
        elif field_type == int:
            example_data[field_name] = 42
        elif hasattr(field_type, "__origin__") and field_type.__origin__ is list:
            item_type = field_type.__args__[0] if field_type.__args__ else str
            example_data[field_name] = [f"Example item {i+1}" for i in range(3)]
        else:
            example_data[field_name] = "Example value"
    json_str = json.dumps(example_data, indent=2, ensure_ascii=False)

    return json_str.replace("{", "{{").replace("}", "}}")
