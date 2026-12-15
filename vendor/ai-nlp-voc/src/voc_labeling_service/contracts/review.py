"""Public single-review request contract and internal job marker."""

from types import MappingProxyType

from pydantic import Field

from .common import StrictFrozenModel
from .job import InputFormat, LabelJobRequest


SINGLE_REVIEW_FIELD_MAP = MappingProxyType(
    {
        "client_row_id": "client_row_id",
        "text": "review_content",
    }
)


class ReviewLabelJobRequest(StrictFrozenModel):
    """One raw review submitted through the asynchronous labeling facade."""

    review_content: str = Field(
        min_length=1,
        max_length=100_000,
        description="评论原文",
        repr=False,
    )


def is_single_review_request(request: LabelJobRequest) -> bool:
    """Identify jobs created through the privacy-preserving facade."""

    return (
        request.input_ref.format is InputFormat.JSONL
        and request.input_ref.field_map == SINGLE_REVIEW_FIELD_MAP
    )
