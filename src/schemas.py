"""Structured model contracts; citation integrity is checked separately in code."""
from typing import Literal
from functools import lru_cache
from pydantic import BaseModel, ConfigDict, Field, create_model

class Claim(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str = Field(min_length=1)
    chunk_ids: list[str] = Field(min_length=1)

class AnswerSchema(BaseModel):
    model_config = ConfigDict(extra='forbid')
    disposition: Literal['answered', 'needs_clarification', 'needs_support']
    claims: list[Claim] = Field(default_factory=list, description='The complete answer when disposition is answered.')
    message: str = Field(default='', description='Clarification or abstention only. Empty for an answered disposition.')

@lru_cache(maxsize=16)
def answer_schema_for_evidence(count):
    """Constrain generation to the short references available in this request."""
    if not 1 <= count <= 64:
        raise ValueError('Expected between 1 and 64 evidence passages')
    reference_type = Literal.__getitem__(tuple(f'S{i}' for i in range(1, count + 1)))
    claim_type = create_model(
        f'EvidenceClaim{count}', __base__=Claim,
        chunk_ids=(list[reference_type], Field(min_length=1, description='Supporting source references from this request.')),
    )
    return create_model(f'EvidenceAnswer{count}', __base__=AnswerSchema,
                        claims=(list[claim_type], Field(default_factory=list,
                                description='Complete answer, with source references for every claim.')))
