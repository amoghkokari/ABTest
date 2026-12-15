"""Small, explicit stdlib-only contracts for the offline workflow."""
from dataclasses import dataclass, asdict


class SchemaValidationError(ValueError):
    """Invalid input or malformed backend output."""


class BackendError(RuntimeError):
    """Explicit backend failure; never substitute another backend."""


@dataclass(frozen=True)
class Brief:
    product: str
    audience: str
    goal: str

    def __post_init__(self):
        for name, value in asdict(self).items():
            if not isinstance(value, str) or not 3 <= len(value.strip()) <= 1000:
                raise SchemaValidationError(f"{name} must contain 3 to 1000 characters")


def validate(stage, value):
    """Validate the untrusted adapter boundary, not just our own fake."""
    if not isinstance(value, dict):
        raise SchemaValidationError(f"{stage}: expected an object")
    expected = {
        'hypothesis': ('statement', 'metric', 'assumptions'),
        'variants': ('A', 'B'),
        'feedback': ('label', 'observations'),
    }[stage]
    if set(value) != set(expected):
        raise SchemaValidationError(f"{stage}: expected fields {', '.join(expected)}")
    if stage == 'hypothesis':
        if not all(isinstance(value[k], str) and value[k].strip() for k in ('statement', 'metric')) or not isinstance(value['assumptions'], list) or not all(isinstance(x, str) for x in value['assumptions']):
            raise SchemaValidationError('hypothesis: invalid field values')
    elif stage == 'variants':
        for key in expected:
            variant = value[key]
            if not isinstance(variant, dict) or set(variant) != {'subject', 'body'} or not all(isinstance(x, str) and x.strip() for x in variant.values()):
                raise SchemaValidationError(f'variants: invalid variant {key}')
        if value['A'] == value['B']:
            raise SchemaValidationError('variants: A and B must differ')
    elif value['label'] != 'SYNTHETIC — NOT CUSTOMER EVIDENCE' or not isinstance(value['observations'], list) or not value['observations'] or not all(isinstance(x, str) and x.strip() for x in value['observations']):
        raise SchemaValidationError('feedback: missing synthetic label or observations')
    return value
