import json
from pathlib import Path


TEMPORAL_KEYS = {"time", "timestamp", "TimeStamp"}

PROJECT_ROOT = Path(__file__).resolve().parents[3]
SRC_ROOT = PROJECT_ROOT / "src"
PACKAGE_ROOT = SRC_ROOT / "cfx_examiner"
DATA_DIR = PROJECT_ROOT / "data"
EXCEL_DATA_DIR = DATA_DIR / "excel"
CODE_GENERATOR_ROOT = PACKAGE_ROOT / "code_generator"
GENERATED_SCRIPTS_DIR = CODE_GENERATOR_ROOT / "generated_scripts"
GENERATED_REVIEWED_DIR = GENERATED_SCRIPTS_DIR / "reviewed"
GENERATED_NOT_REVIEWED_DIR = GENERATED_SCRIPTS_DIR / "not_reviewed"
VALIDATOR_REGISTRY_PATH = GENERATED_SCRIPTS_DIR / "registry.json"

EXCEL_PATH = EXCEL_DATA_DIR / "cfx_raw_flow_evidence.xlsx"
EVENT_DATA_DIR = DATA_DIR / "event_data"
EVENT_VALIDATORS_DIRNAME = "validators"
EVENT_VALIDATOR_REVIEWED_DIRNAME = "reviewed"
EVENT_VALIDATOR_NOT_REVIEWED_DIRNAME = "not_reviewed"
SHARED_DATA_DIR = DATA_DIR / "shared"
RESEARCH_CACHE_DIR = SHARED_DATA_DIR / "research_cache"
EVENT_SAMPLES_PATH = EVENT_DATA_DIR / "event_samples.json"


def get_event_validators_dir(event_name: str) -> Path:
    return EVENT_DATA_DIR / event_name / EVENT_VALIDATORS_DIRNAME


def get_event_reviewed_validators_dir(event_name: str) -> Path:
    return get_event_validators_dir(event_name) / EVENT_VALIDATOR_REVIEWED_DIRNAME


def get_event_not_reviewed_validators_dir(event_name: str) -> Path:
    return get_event_validators_dir(event_name) / EVENT_VALIDATOR_NOT_REVIEWED_DIRNAME


def load_event_samples() -> dict:
    if not EVENT_SAMPLES_PATH.exists():
        print(f"[WARNING] event samples file not found: {EVENT_SAMPLES_PATH}")
        return {}

    try:
        with EVENT_SAMPLES_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
        print(f"[WARNING] event samples file is not a dict: {EVENT_SAMPLES_PATH}")
        return {}
    except Exception as exc:
        print(f"[ERROR] failed to read event samples: {exc}")
        return {}


def load_event_sample(event_name: str):
    return load_event_samples().get(event_name)


def load_event_sample_text(event_name: str) -> str:
    sample = load_event_sample(event_name)
    if sample is None:
        return ""
    if isinstance(sample, str):
        try:
            sample = json.loads(sample)
        except Exception:
            return sample
    return json.dumps(_strip_temporal_fields(sample), ensure_ascii=False, indent=2)


def load_event_sample_flow_text(event_name: str) -> str:
    path = EVENT_DATA_DIR / event_name / "sample_flow.json"
    if not path.exists() or not path.is_file():
        return ""
    try:
        raw = path.read_text(encoding="utf-8")
    except Exception:
        return ""
    try:
        parsed = json.loads(raw)
    except Exception:
        return raw
    return json.dumps(_strip_temporal_fields(parsed), ensure_ascii=False, indent=2)


def _strip_temporal_fields(value):
    if isinstance(value, dict):
        sanitized = {
            key: _strip_temporal_fields(item)
            for key, item in value.items()
            if key not in TEMPORAL_KEYS
        }
        if "event_name" in sanitized:
            sanitized = {
                key: item for key, item in sanitized.items() if not isinstance(item, dict)
            }
        return sanitized
    if isinstance(value, list):
        return [_strip_temporal_fields(item) for item in value]
    return value
