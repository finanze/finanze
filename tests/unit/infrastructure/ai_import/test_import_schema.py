import pytest
from domain.entity import Feature
from domain.template_fields import TEMPLATE_FIELD_MATRIX
from domain.template_type import TemplateType
from infrastructure.ai_import.import_schema import (
    build_schema,
    import_schema_fields,
    signed_amounts,
)

# Anthropic structured outputs reject schemas over these documented limits
MAX_UNION_PARAMETERS = 16
MAX_OPTIONAL_PARAMETERS = 24

IMPORTABLE = [
    (feature, product, fields)
    for feature in (Feature.POSITION, Feature.TRANSACTIONS)
    for product, fields in TEMPLATE_FIELD_MATRIX.get(feature, {}).items()
]


@pytest.mark.parametrize(
    "feature,product,fields",
    IMPORTABLE,
    ids=[f"{feature.value}-{product.value}" for feature, product, _ in IMPORTABLE],
)
def test_strict_schemas_stay_within_structured_output_limits(feature, product, fields):
    importable = [
        field for field in fields if field.template_type != TemplateType.EXPORT
    ]
    schema = build_schema(
        import_schema_fields(importable),
        product,
        omit_empty=False,
        balance=signed_amounts(feature, product),
    )
    row = schema["properties"]["rows"]["items"]
    properties = row["properties"]

    unions = [
        name for name, prop in properties.items() if isinstance(prop["type"], list)
    ]
    optional = [name for name in properties if name not in row["required"]]
    assert len(unions) <= MAX_UNION_PARAMETERS
    assert len(optional) <= MAX_OPTIONAL_PARAMETERS
